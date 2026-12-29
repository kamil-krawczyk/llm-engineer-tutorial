# plik: 03-pamiec-durable-sandbox/test_pamiec_durable_sandbox.py
"""Testy pamięci warstwowej (wersjonowanie + TTL), Durable Execution i realnego sandboxa."""

from __future__ import annotations

from pathlib import Path

import pytest

from pamiec_durable_sandbox import (
    DziennikDurableExecution,
    PamiecWarstwowaSQLite,
    naiwny_filtr_stringow_przepuszcza,
    zbuduj_polecenie_docker_sandbox,
)


def test_pamiec_warstwowa_wersjonuje_fakty_respektuje_ttl_i_izoluje_uzytkownikow(
    tmp_path: Path,
) -> None:
    pamiec = PamiecWarstwowaSQLite(tmp_path / "memory.db")
    v1 = pamiec.zapisz_fakt("u1", "waluta", "PLN", ttl_s=60.0, teraz_ts=1000.0)
    v2 = pamiec.zapisz_fakt("u1", "waluta", "EUR", ttl_s=60.0, teraz_ts=1010.0)
    pamiec.zapisz_fakt("u2", "waluta", "USD", ttl_s=60.0, teraz_ts=1010.0)

    assert (v1, v2) == (1, 2)
    assert pamiec.pobierz_aktywne_fakty("u1", teraz_ts=1020.0) == {"waluta": "EUR"}
    assert pamiec.pobierz_aktywne_fakty("u2", teraz_ts=1020.0) == {"waluta": "USD"}
    # Po upływie TTL wygasły fakt nie wraca do kontekstu
    assert pamiec.pobierz_aktywne_fakty("u1", teraz_ts=1200.0) == {}

    pamiec.zapisz_epizod("u1", "migracja_sql", "Zawsze sprawdzaj LIMIT przed SELECT", sukces=True)
    epizody = pamiec.pobierz_epizody("u1")
    assert epizody == [("migracja_sql", "Zawsze sprawdzaj LIMIT przed SELECT", True)]


def test_durable_execution_nie_powtarza_ukonczonego_kroku_po_awarii(tmp_path: Path) -> None:
    dziennik = DziennikDurableExecution(tmp_path / "durable.db")
    licznik_kroku_1 = 0
    licznik_kroku_2 = 0

    def krok_1_drogi_llm() -> dict[str, object]:
        nonlocal licznik_kroku_1
        licznik_kroku_1 += 1
        return {"plan": "wygeneruj_raport_q3"}

    def krok_2_niestabilne_api(ma_pasc: bool) -> dict[str, object]:
        nonlocal licznik_kroku_2
        licznik_kroku_2 += 1
        if ma_pasc:
            raise ConnectionError("Symulowany restart podu w kroku 2!")
        return {"status": "wyslano"}

    # Przebieg 1: krok 1 udany, krok 2 pada (crash serwera)
    w1 = dziennik.wykonaj_aktywnosc("wf-900", "krok_1", krok_1_drogi_llm)
    assert w1 == {"plan": "wygeneruj_raport_q3"}
    with pytest.raises(ConnectionError):
        dziennik.wykonaj_aktywnosc("wf-900", "krok_2", lambda: krok_2_niestabilne_api(True))

    # Przebieg 2 po restarcie: krok 1 odtwarzany z dziennika (licznik nadal == 1!), krok 2 kończy
    dziennik_po_restarcie = DziennikDurableExecution(tmp_path / "durable.db")
    w1_replay = dziennik_po_restarcie.wykonaj_aktywnosc("wf-900", "krok_1", krok_1_drogi_llm)
    w2_ok = dziennik_po_restarcie.wykonaj_aktywnosc(
        "wf-900", "krok_2", lambda: krok_2_niestabilne_api(False)
    )
    assert w1_replay == w1
    assert w2_ok == {"status": "wyslano"}
    assert licznik_kroku_1 == 1
    assert licznik_kroku_2 == 2


def test_red_team_obejscie_blacklisty_vs_flaga_izolacji_docker() -> None:
    obejscie = 's = __import__("soc" + "ket"); print(s.__name__)'
    # Dowód red-teamingowy: naiwny filtr napisów przepuszcza dynamiczny import!
    assert naiwny_filtr_stringow_przepuszcza(obejscie) is True

    cmd = zbuduj_polecenie_docker_sandbox("print(2 + 2)")
    assert "--network=none" in cmd
    assert "--read-only" in cmd
    assert "--cap-drop=ALL" in cmd
    assert "--user=65534:65534" in cmd
    assert "--pids-limit=32" in cmd
