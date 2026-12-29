# plik: 02-evals-i-ci-gate/eval_gate.py
"""Silnik ewaluacji: Recall@k, MRR, Cohen's kappa dla LLM-as-a-Judge oraz bramka CI/CD."""

from __future__ import annotations

from dataclasses import dataclass


def policz_recall_at_k(zwrocone_ids: list[str], oczekiwane_ids: set[str], k: int) -> float:
    """Odsetek oczekiwanych dokumentów obecnych w Top-K wyników wyszukiwania."""
    if k <= 0:
        raise ValueError("Parametr k musi być dodatni.")
    if not oczekiwane_ids:
        return 1.0
    trafione = len(set(zwrocone_ids[:k]) & oczekiwane_ids)
    return trafione / len(oczekiwane_ids)


def policz_mrr(listy_zwrocone: list[list[str]], listy_oczekiwane: list[set[str]]) -> float:
    """Mean Reciprocal Rank: średnia z 1/pozycja pierwszego trafnego dokumentu."""
    if len(listy_zwrocone) != len(listy_oczekiwane) or not listy_zwrocone:
        raise ValueError("Listy zapytań muszą być równej, niezerowej długości.")

    suma_rr = 0.0
    for zwrocone, oczekiwane in zip(listy_zwrocone, listy_oczekiwane, strict=True):
        rr = 0.0
        for pozycja, doc_id in enumerate(zwrocone, start=1):
            if doc_id in oczekiwane:
                rr = 1.0 / pozycja
                break
        suma_rr += rr
    return suma_rr / len(listy_zwrocone)


def policz_cohens_kappa(oceny_czlowieka: list[bool], oceny_sedziego: list[bool]) -> float:
    """Liczy współczynnik zgodności Cohen's kappa korygowany o przypadkową zbieżność.

    Wzór: kappa = (p_o - p_e) / (1 - p_e).
    Wartość >= 0.70 oznacza dobrze skalibrowanego sędziego LLM-as-a-Judge.
    """
    if len(oceny_czlowieka) != len(oceny_sedziego) or not oceny_czlowieka:
        raise ValueError("Listy ocen muszą mieć tę samą, niezerową długość.")

    n = len(oceny_czlowieka)
    zgodne = sum(1 for a, b in zip(oceny_czlowieka, oceny_sedziego, strict=True) if a == b)
    p_o = zgodne / n

    p_h_true = sum(1 for a in oceny_czlowieka if a) / n
    p_j_true = sum(1 for b in oceny_sedziego if b) / n
    p_e = p_h_true * p_j_true + (1.0 - p_h_true) * (1.0 - p_j_true)

    if p_e == 1.0:
        return 1.0 if p_o == 1.0 else 0.0
    return round((p_o - p_e) / (1.0 - p_e), 4)


@dataclass(frozen=True, slots=True)
class WynikPrzebieguEval:
    wersja_promptu: str
    pass_rate: float
    recall_at_5: float
    sredni_koszt_usd: float


@dataclass(frozen=True, slots=True)
class DecyzjaBramkiCI:
    przepuszczono: bool
    powody_blokady: list[str]


def ocen_bramke_ci(
    baseline: WynikPrzebieguEval,
    kandydat: WynikPrzebieguEval,
    *,
    max_spadek_pass_rate: float = 0.02,
    max_spadek_recall: float = 0.03,
    max_wzrost_kosztu_mnoznik: float = 1.25,
) -> DecyzjaBramkiCI:
    """Bramka CI/CD blokująca wdrożenie przy regresji jakości lub skoku kosztu."""
    powody: list[str] = []

    if kandydat.pass_rate < baseline.pass_rate - max_spadek_pass_rate:
        powody.append(
            f"Regresja pass_rate: {kandydat.pass_rate:.3f} < "
            f"{baseline.pass_rate - max_spadek_pass_rate:.3f} (baseline {baseline.pass_rate:.3f})."
        )
    if kandydat.recall_at_5 < baseline.recall_at_5 - max_spadek_recall:
        powody.append(
            f"Regresja Recall@5: {kandydat.recall_at_5:.3f} < "
            f"{baseline.recall_at_5 - max_spadek_recall:.3f}."
        )
    if kandydat.sredni_koszt_usd > baseline.sredni_koszt_usd * max_wzrost_kosztu_mnoznik:
        powody.append(
            f"Wzrost kosztu przekracza limit {max_wzrost_kosztu_mnoznik:.2f}x: "
            f"${kandydat.sredni_koszt_usd:.4f} vs baseline ${baseline.sredni_koszt_usd:.4f}."
        )

    return DecyzjaBramkiCI(przepuszczono=len(powody) == 0, powody_blokady=powody)
