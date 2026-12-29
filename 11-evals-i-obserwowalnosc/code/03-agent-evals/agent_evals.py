# plik: 03-agent-evals/agent_evals.py
"""Ewaluacja agentów: Trajectory Evaluation, pass@k vs pass^k oraz Multi-Turn User Simulator."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True, slots=True)
class WywolanieKroku:
    narzedzie: str
    argumenty: dict[str, object]


@dataclass(frozen=True, slots=True)
class OcenaTrajektorii:
    sukces: bool
    recall_narzedzi: float
    liczba_krokow: int
    naruszenia: list[str]


def ocen_trajektorie(
    trajektoria: list[WywolanieKroku],
    *,
    wymagane_narzedzia: set[str],
    zakazane_narzedzia: set[str] | None = None,
    max_krokow: int = 5,
) -> OcenaTrajektorii:
    """Ocenia ścieżkę działania agenta (nie tylko tekst odpowiedzi końcowej!)."""
    zakazane = zakazane_narzedzia or set()
    uzyte = [k.narzedzie for k in trajektoria]
    zbior_uzytych = set(uzyte)
    naruszenia: list[str] = []

    trafione_zakazane = sorted(zbior_uzytych & zakazane)
    if trafione_zakazane:
        naruszenia.append(f"Użyto zakazanych narzędzi: {trafione_zakazane}")

    brakujace = sorted(wymagane_narzedzia - zbior_uzytych)
    if brakujace:
        naruszenia.append(f"Brak wymaganych narzędzi: {brakujace}")

    if len(trajektoria) > max_krokow:
        naruszenia.append(f"Przekroczono budżet kroków: {len(trajektoria)} > {max_krokow}")

    recall = (
        len(wymagane_narzedzia & zbior_uzytych) / len(wymagane_narzedzia)
        if wymagane_narzedzia
        else 1.0
    )
    return OcenaTrajektorii(
        sukces=len(naruszenia) == 0,
        recall_narzedzi=round(recall, 4),
        liczba_krokow=len(trajektoria),
        naruszenia=naruszenia,
    )


def policz_pass_at_k(n: int, c: int, k: int) -> float:
    """Szansa, że co najmniej 1 z k losowych prób (spośród n, z c sukcesami) zakończy się sukcesem.

    Estymator bezobciążeniowy z pracy Codex/HumanEval: 1 - C(n - c, k) / C(n, k).
    """
    if not (0 < k <= n) or not (0 <= c <= n):
        raise ValueError("Wymagane: 0 < k <= n oraz 0 <= c <= n.")
    if n - c < k:
        return 1.0
    return round(1.0 - (math.comb(n - c, k) / math.comb(n, k)), 4)


def policz_pass_pow_k(n: int, c: int, k: int) -> float:
    """Szansa, że WSZYSTKIE k niezależnych przebiegów z rzędu zakończą się sukcesem (p^k).

    Kluczowa metryka niezawodności produkcyjnej (tau-bench): przy p=0.80, pass^5 = 0.3277!
    """
    if n <= 0 or k <= 0 or not (0 <= c <= n):
        raise ValueError("Wymagane: n > 0, k > 0 oraz 0 <= c <= n.")
    p = c / n
    return round(p**k, 4)


class AgentKonwersacyjny(Protocol):
    def odpowiedz(self, historia: list[tuple[str, str]]) -> str: ...


class SymulatorUzytkownika(Protocol):
    def nastepna_wiadomosc(self, historia: list[tuple[str, str]]) -> str | None: ...


@dataclass(frozen=True, slots=True)
class WynikSymulacjiWieloturowej:
    cel_osiagniety: bool
    liczba_tur: int
    historia: list[tuple[str, str]]


def uruchom_symulacje_wieloturowa(
    agent: AgentKonwersacyjny,
    symulator: SymulatorUzytkownika,
    *,
    fraza_celu: str,
    max_tur: int = 5,
) -> WynikSymulacjiWieloturowej:
    """Przeprowadza zautomatyzowaną rozmowę wieloturową (Multi-Turn User Simulator Eval)."""
    historia: list[tuple[str, str]] = []
    for tura in range(1, max_tur + 1):
        wiadomosc_usera = symulator.nastepna_wiadomosc(historia)
        if wiadomosc_usera is None:
            break
        historia.append(("user", wiadomosc_usera))
        odp = agent.odpowiedz(historia)
        historia.append(("assistant", odp))
        if fraza_celu.lower() in odp.lower():
            return WynikSymulacjiWieloturowej(
                cel_osiagniety=True,
                liczba_tur=tura,
                historia=historia,
            )

    return WynikSymulacjiWieloturowej(
        cel_osiagniety=False,
        liczba_tur=len([r for r, _ in historia if r == "user"]),
        historia=historia,
    )
