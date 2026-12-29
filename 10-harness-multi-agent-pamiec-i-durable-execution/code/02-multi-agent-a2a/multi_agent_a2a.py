# plik: 02-multi-agent-a2a/multi_agent_a2a.py
"""Orkiestrator wieloagentowy (izolacja kontekstu, budżet, trace_id) i kontrakt A2A Agent Card."""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field


class AgentCardA2A(BaseModel):
    """Minimalny kontrakt wizytówki A2A (`/.well-known/agent.json`) do odkrywania agentów."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=2)
    url: str = Field(pattern=r"^https?://")
    version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    skills: list[str] = Field(min_length=1)
    auth_schemes: list[str] = Field(default_factory=lambda: ["oauth2"])


class ZadanieSubagenta(BaseModel):
    """Wąski, izolowany kontrakt przekazywany subagentowi (bez pełnej historii rozmowy)."""

    model_config = ConfigDict(frozen=True)

    trace_id: str
    cel: str
    limit_kosztu_usd: float = Field(gt=0.0)


class WynikSubagenta(BaseModel):
    """Zwięzły artefakt zwracany orkiestratorowi (ślad narzędzi zostaje w subagencie)."""

    model_config = ConfigDict(frozen=True)

    agent: str
    trace_id: str
    podsumowanie: str
    koszt_usd: float = Field(ge=0.0)
    zuzyte_tokeny_wewnetrzne: int = Field(ge=0)


class Subagent(Protocol):
    nazwa: str

    async def wykonaj(self, zadanie: ZadanieSubagenta) -> WynikSubagenta: ...


@dataclass(slots=True)
class RaportOrkiestratora:
    trace_id: str
    synteza: str
    laczny_koszt_usd: float
    tokeny_zaoszczedzone_przez_izolacje: int
    wyniki_subagentow: list[WynikSubagenta] = field(default_factory=list)


class BladBudzetuRoju(RuntimeError):
    """Podnoszony, gdy łączny koszt podzadań przekracza budżet główny orkiestratora."""


class OrkiestratorSubagentow:
    """Równolegle uruchamia wyspecjalizowanych subagentów z twardym budżetem i wspólnym trace_id."""

    def __init__(self, subagenci: Sequence[Subagent], *, max_budzet_usd: float = 0.50) -> None:
        if not subagenci:
            raise ValueError("Orkiestrator wymaga co najmniej jednego subagenta.")
        self._subagenci = list(subagenci)
        self._max_budzet_usd = max_budzet_usd

    async def wykonaj_rownolegle(self, trace_id: str, cel_glowny: str) -> RaportOrkiestratora:
        budzet_na_agenta = round(self._max_budzet_usd / len(self._subagenci), 6)
        zadania = [
            agent.wykonaj(
                ZadanieSubagenta(
                    trace_id=trace_id,
                    cel=f"{cel_glowny} [obszar: {agent.nazwa}]",
                    limit_kosztu_usd=budzet_na_agenta,
                )
            )
            for agent in self._subagenci
        ]
        wyniki = await asyncio.gather(*zadania)

        laczny_koszt = round(sum(w.koszt_usd for w in wyniki), 6)
        if laczny_koszt > self._max_budzet_usd:
            raise BladBudzetuRoju(
                f"Przekroczono budżet orkiestratora: ${laczny_koszt:.4f} > "
                f"${self._max_budzet_usd:.4f}."
            )

        # Izolacja kontekstu: do głównego promptu trafiają tylko krótkie podsumowania
        tokeny_wew = sum(w.zuzyte_tokeny_wewnetrzne for w in wyniki)
        tokeny_podsumowan = sum(max(1, len(w.podsumowanie) // 4) for w in wyniki)
        zaoszczedzone = max(0, tokeny_wew - tokeny_podsumowan)

        synteza = " | ".join(f"[{w.agent}] {w.podsumowanie}" for w in wyniki)
        return RaportOrkiestratora(
            trace_id=trace_id,
            synteza=synteza,
            laczny_koszt_usd=laczny_koszt,
            tokeny_zaoszczedzone_przez_izolacje=zaoszczedzone,
            wyniki_subagentow=list(wyniki),
        )
