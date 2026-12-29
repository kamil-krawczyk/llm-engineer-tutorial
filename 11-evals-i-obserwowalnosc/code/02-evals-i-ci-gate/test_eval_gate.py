# plik: 02-evals-i-ci-gate/test_eval_gate.py
"""Testy metryk RAG (Recall@k, MRR), kalibracji Cohen's kappa oraz bramki CI/CD."""

from __future__ import annotations

import pytest

from eval_gate import (
    WynikPrzebieguEval,
    ocen_bramke_ci,
    policz_cohens_kappa,
    policz_mrr,
    policz_recall_at_k,
)


def test_recall_at_k_i_mrr_licza_poprawne_wartosci() -> None:
    assert policz_recall_at_k(["d1", "d2", "d3"], {"d2", "d4"}, k=3) == pytest.approx(0.5)
    assert policz_recall_at_k(["d1", "d2", "d3"], {"d2", "d4"}, k=1) == pytest.approx(0.0)

    # Zapytanie 1: trafienie na 1. pozycji (1.0), Zapytanie 2: na 2. pozycji (0.5) -> MRR = 0.75
    mrr = policz_mrr(
        [["d1", "d2"], ["d9", "d3", "d4"]],
        [{"d1"}, {"d3"}],
    )
    assert mrr == pytest.approx(0.75)


def test_cohens_kappa_demaskuje_leniwego_sedziego_mowiacego_zawsze_true() -> None:
    # 90% pozytywnych przykładów: leniwy sędzia mówiący zawsze True ma 90% accuracy, ale kappa=0!
    czlowiek = [True] * 9 + [False]
    leniwy_sedzia = [True] * 10
    assert policz_cohens_kappa(czlowiek, leniwy_sedzia) == pytest.approx(0.0)

    # Dobrze skalibrowany sędzia (zgodny w 9/10 na zbalansowanym zbiorze) -> kappa = 0.80
    czlowiek_bal = [True, True, True, True, True, False, False, False, False, False]
    dobry_sedzia = [True, True, True, True, False, False, False, False, False, False]
    assert policz_cohens_kappa(czlowiek_bal, dobry_sedzia) == pytest.approx(0.8)


def test_bramka_ci_blokuje_regresje_promptu_oraz_skok_kosztu() -> None:
    baseline = WynikPrzebieguEval(
        wersja_promptu="v1", pass_rate=0.92, recall_at_5=0.88, sredni_koszt_usd=0.010
    )

    dobry_pr = WynikPrzebieguEval(
        wersja_promptu="v2_ok", pass_rate=0.94, recall_at_5=0.87, sredni_koszt_usd=0.011
    )
    assert ocen_bramke_ci(baseline, dobry_pr).przepuszczono is True

    # Celowa regresja promptu (spadek pass_rate z 0.92 na 0.85) + 2x wyższy koszt!
    regresja_pr = WynikPrzebieguEval(
        wersja_promptu="v2_bad", pass_rate=0.85, recall_at_5=0.88, sredni_koszt_usd=0.020
    )
    decyzja = ocen_bramke_ci(baseline, regresja_pr)
    assert decyzja.przepuszczono is False
    assert len(decyzja.powody_blokady) == 2
    assert any("Regresja pass_rate" in p for p in decyzja.powody_blokady)
    assert any("Wzrost kosztu" in p for p in decyzja.powody_blokady)
