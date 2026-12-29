# plik: 03-agentic-rag/agentic_rag.py
"""Agentic RAG: iteracyjna dekompozycja zapytań, wybór narzędzia (RAG/SQL/Grep) i limit kroków."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field


class KrokPlanuWyszukiwania(BaseModel):
    """Strukturalna decyzja planera: jakie źródło odpytać lub czy dowody wystarczą."""

    model_config = ConfigDict(extra="forbid")

    akcja: Literal["szukaj_rag", "szukaj_kod_grep", "zapytaj_sql", "odpowiedz"]
    zapytanie: str = Field(min_length=1)
    uzasadnienie: str = Field(min_length=3)


@dataclass(frozen=True, slots=True)
class DowodZrodlowy:
    zrodlo: Literal["rag", "grep", "sql"]
    id_dowodu: str
    tresc: str
    trafnosc: float


class PlanerAgenticRAG(Protocol):
    """Interfejs modelu decydującego o kolejnym kroku wyszukiwania (w testach deterministyczny)."""

    def zaplanuj_krok(
        self,
        pytanie_uzytkownika: str,
        zebrane_dowody: list[DowodZrodlowy],
    ) -> KrokPlanuWyszukiwania: ...


class IndeksDowodow(Protocol):
    def szukaj_rag(self, zapytanie: str) -> list[DowodZrodlowy]: ...
    def szukaj_grep(self, wzorzec: str) -> list[DowodZrodlowy]: ...
    def wykonaj_sql(self, zapytanie_opisowe: str) -> list[DowodZrodlowy]: ...


@dataclass(slots=True)
class RaportAgenticRAG:
    status: Literal["answered", "insufficient_evidence", "max_steps_reached"]
    odpowiedz: str
    cytowania: list[str]
    kroki_wykonane: int
    sciezka_narzedzi: list[str] = field(default_factory=list)


class SilnikAgenticRAG:
    """Pętla Agentic RAG z twardym budżetem iteracji, deduplikacją dowodów i odmową bez źródeł."""

    def __init__(
        self,
        indeks: IndeksDowodow,
        *,
        max_krokow: int = 4,
        min_trafnosc_dowodu: float = 0.55,
    ) -> None:
        self._indeks = indeks
        self._max_krokow = max_krokow
        self._min_trafnosc = min_trafnosc_dowodu

    def odpowiedz(self, pytanie: str, planer: PlanerAgenticRAG) -> RaportAgenticRAG:
        zebrane: dict[str, DowodZrodlowy] = {}
        sciezka: list[str] = []

        for krok_nr in range(1, self._max_krokow + 1):
            plan = planer.zaplanuj_krok(pytanie, list(zebrane.values()))
            sciezka.append(f"{plan.akcja}:{plan.zapytanie}")

            if plan.akcja == "odpowiedz":
                mocne = [d for d in zebrane.values() if d.trafnosc >= self._min_trafnosc]
                if not mocne:
                    return RaportAgenticRAG(
                        status="insufficient_evidence",
                        odpowiedz="Brak wystarczających dowodów w dostępnych źródłach.",
                        cytowania=[],
                        kroki_wykonane=krok_nr,
                        sciezka_narzedzi=sciezka,
                    )
                cytowania = sorted(d.id_dowodu for d in mocne)
                streszczenie = " | ".join(f"[{d.id_dowodu}] {d.tresc}" for d in mocne)
                return RaportAgenticRAG(
                    status="answered",
                    odpowiedz=f"Synteza na podstawie {len(mocne)} źródeł: {streszczenie}",
                    cytowania=cytowania,
                    kroki_wykonane=krok_nr,
                    sciezka_narzedzi=sciezka,
                )

            if plan.akcja == "szukaj_rag":
                wyniki = self._indeks.szukaj_rag(plan.zapytanie)
            elif plan.akcja == "szukaj_kod_grep":
                wyniki = self._indeks.szukaj_grep(plan.zapytanie)
            else:
                wyniki = self._indeks.wykonaj_sql(plan.zapytanie)

            for dowod in wyniki:
                poprzedni = zebrane.get(dowod.id_dowodu)
                if poprzedni is None or dowod.trafnosc > poprzedni.trafnosc:
                    zebrane[dowod.id_dowodu] = dowod

        return RaportAgenticRAG(
            status="max_steps_reached",
            odpowiedz="Osiągnięto limit kroków wyszukiwania — zwrócono częściowe dowody.",
            cytowania=sorted(
                d.id_dowodu for d in zebrane.values() if d.trafnosc >= self._min_trafnosc
            ),
            kroki_wykonane=self._max_krokow,
            sciezka_narzedzi=sciezka,
        )


def czy_warto_wdrazac_graphrag(
    *,
    liczba_dokumentow: int,
    pytania_wieloskokowe_procent: float,
    pytania_globalne_caly_korpus_procent: float,
    czestotliwosc_zmian_dziennie: int,
) -> tuple[bool, str]:
    """Deterministyczna heurystyka ADR: kiedy GraphRAG zwraca koszt indeksacji encji."""
    if czestotliwosc_zmian_dziennie > 500:
        return (
            False,
            "Zbyt wysoka zmienność korpusu (>500 zmian/dzień): koszt przebudowy grafu encji "
            "przekracza zysk — wybierz hybrydowy RAG + Agentic RAG.",
        )
    if (
        liczba_dokumentow >= 1_000
        and (pytania_wieloskokowe_procent >= 30.0 or pytania_globalne_caly_korpus_procent >= 25.0)
    ):
        return (
            True,
            "Wysoki udział pytań wieloskokowych/globalnych przy stabilnym korpusie — "
            "rozważ GraphRAG jako warstwę uzupełniającą nad hybrydą BM25 + wektory.",
        )
    return (
        False,
        "Standardowe zapytania lokalne/faktograficzne: hybrydowy RAG + Reranker + Agentic RAG "
        "jest prostszy, tańszy i łatwiejszy w utrzymaniu niż GraphRAG.",
    )
