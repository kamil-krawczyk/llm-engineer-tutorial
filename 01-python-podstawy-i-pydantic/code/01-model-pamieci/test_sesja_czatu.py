# plik: 01-model-pamieci/test_sesja_czatu.py
"""Testy izolacji referencji, context managera i łańcucha wyjątków."""

from __future__ import annotations

from pathlib import Path

import pytest

from sesja_czatu import (
    BladHistoriiCzatu,
    DziennikSesjiLLM,
    dodaj_wiadomosc_bezpiecznie,
    filtruj_wiadomosci_uzytkownika,
    wczytaj_historie_jsonl,
)


def test_brak_wycieku_miedzy_sesjami_i_brak_mutacji_wejscia() -> None:
    sesja_a = dodaj_wiadomosc_bezpiecznie("Cześć z firmy A")
    sesja_b = dodaj_wiadomosc_bezpiecznie("Tajne pytanie firmy B")

    assert len(sesja_a) == 1
    assert len(sesja_b) == 1
    assert sesja_a is not sesja_b

    # Głęboka kopia chroni również słowniki wewnątrz listy
    sesja_a2 = dodaj_wiadomosc_bezpiecznie("Drugie pytanie", historia=sesja_a)
    sesja_a2[0]["content"] = "ZMODYFIKOWANO"
    assert sesja_a[0]["content"] == "Cześć z firmy A"


def test_filtruj_wiadomosci_uzytkownika() -> None:
    historia = [
        {"role": "system", "content": "Jesteś asystentem."},
        {"role": "user", "content": "  Ile kosztuje GPT?  "},
        {"role": "assistant", "content": "Zależy od modelu."},
        {"role": "user", "content": "   "},
    ]
    assert filtruj_wiadomosci_uzytkownika(historia) == ["Ile kosztuje GPT?"]


def test_context_manager_zamyka_plik_nawet_przy_wyjatku(tmp_path: Path) -> None:
    sciezka = tmp_path / "logi" / "sesja.jsonl"
    dziennik = DziennikSesjiLLM(sciezka)

    with pytest.raises(ValueError, match="Symulowana awaria API"), dziennik as d:
        d.zapisz({"role": "user", "content": "Pierwszy krok"})
        raise ValueError("Symulowana awaria API")

    assert dziennik.zamkniety is True
    assert dziennik.liczba_zapisow == 1
    rekordy = wczytaj_historie_jsonl(sciezka)
    assert rekordy == [{"role": "user", "content": "Pierwszy krok"}]


def test_uszkodzony_jsonl_zachowuje_lancuch_wyjatkow(tmp_path: Path) -> None:
    sciezka = tmp_path / "zepsuty.jsonl"
    sciezka.write_text('{"role": "user"}\n{to nie jest json\n', encoding="utf-8")

    with pytest.raises(BladHistoriiCzatu, match="linia 2") as exc_info:
        wczytaj_historie_jsonl(sciezka)

    assert exc_info.value.__cause__ is not None
    assert type(exc_info.value.__cause__).__name__ == "JSONDecodeError"
