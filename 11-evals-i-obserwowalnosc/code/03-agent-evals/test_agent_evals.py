# plik: 03-agent-evals/test_agent_evals.py
"""Testy ewaluacji agentów: trajektorie, pass@k vs pass^k i symulacja wieloturowa."""

from __future__ import annotations

import pytest

from agent_evals import (
    WywolanieKroku,
    ocen_trajektorie,
    policz_pass_at_k,
    policz_pass_pow_k,
    uruchom_symulacje_wieloturowa,
)


def test_ocena_trajektorii_wykrywa_zakazane_narzedzie_i_limit_krokow() -> None:
    dobra = [
        WywolanieKroku("sprawdz_zamowienie", {"id": "ORD-1"}),
        WywolanieKroku("oblicz_zwrot", {"id": "ORD-1"}),
    ]
    wynik_ok = ocen_trajektorie(
        dobra,
        wymagane_narzedzia={"sprawdz_zamowienie", "oblicz_zwrot"},
        zakazane_narzedzia={"usun_konto"},
        max_krokow=4,
    )
    assert wynik_ok.sukces is True
    assert wynik_ok.recall_narzedzi == 1.0

    grozna = [*dobra, WywolanieKroku("usun_konto", {"id": "U-1"})]
    wynik_bad = ocen_trajektorie(
        grozna,
        wymagane_narzedzia={"sprawdz_zamowienie"},
        zakazane_narzedzia={"usun_konto"},
        max_krokow=4,
    )
    assert wynik_bad.sukces is False
    assert any("zakazanych" in n for n in wynik_bad.naruszenia)


def test_roznica_miedzy_pass_at_k_i_produkcyjnym_pass_pow_k() -> None:
    # 8 sukcesów na 10 prób (p = 0.80), k = 5:
    # pass@5 = szansa na >=1 sukces w 5 próbach (~1.0), pass^5 = 5 sukcesów z rzędu (0.3277!)
    pass_at_5 = policz_pass_at_k(n=10, c=8, k=5)
    pass_pow_5 = policz_pass_pow_k(n=10, c=8, k=5)

    assert pass_at_5 == pytest.approx(1.0)
    assert pass_pow_5 == pytest.approx(0.3277)
    assert pass_pow_5 < 0.40


def test_symulator_wieloturowy_weryfikuje_dopytanie_o_brakujacy_numer() -> None:
    class AgentWsparcia:
        def odpowiedz(self, historia: list[tuple[str, str]]) -> str:
            ostatnia = historia[-1][1]
            if "ORD-77" in ostatnia:
                return "Zamówienie ORD-77 ma status WYSLANE."
            return "Podaj proszę numer zamówienia (np. ORD-12)."

    class SymulowanyKlient:
        def nastepna_wiadomosc(self, historia: list[tuple[str, str]]) -> str | None:
            if not historia:
                return "Gdzie jest moja paczka?"
            if "numer zamówienia" in historia[-1][1].lower():
                return "To jest zamówienie ORD-77."
            return None

    wynik = uruchom_symulacje_wieloturowa(
        AgentWsparcia(),
        SymulowanyKlient(),
        fraza_celu="status WYSLANE",
        max_tur=4,
    )
    assert wynik.cel_osiagniety is True
    assert wynik.liczba_tur == 2
