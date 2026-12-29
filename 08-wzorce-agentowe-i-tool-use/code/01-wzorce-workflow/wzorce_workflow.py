# plik: 01-wzorce-workflow/wzorce_workflow.py
"""Produkcyjne wzorce workflow w czystym Pythonie: Routing, Parallelization, Evaluator-Optimizer."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field


class DecyzjaRoutingu(BaseModel):
    model_config = ConfigDict(frozen=True)

    sciezka: Literal["zwroty", "wsparcie_tech", "sprzedaz"]
    pewnosc: float = Field(ge=0.0, le=1.0)


class OcenaKrytyka(BaseModel):
    model_config = ConfigDict(frozen=True)

    zaakceptowano: bool
    uwagi: str = ""


class ModelTekstowy(Protocol):
    async def generuj(self, prompt: str) -> str: ...


async def workflow_routing(
    wiadomosc: str,
    klasyfikator: Callable[[str], Awaitable[DecyzjaRoutingu]],
    obsluga: dict[str, Callable[[str], Awaitable[str]]],
    *,
    prog_pewnosci: float = 0.75,
) -> tuple[str, str]:
    """Wzorzec Routing: kieruje sprawę do wyspecjalizowanego potoku lub eskaluje przy niskiej
    pewności."""
    decyzja = await klasyfikator(wiadomosc)
    if decyzja.pewnosc < prog_pewnosci:
        return "eskalacja_czlowiek", f"Niska pewność ({decyzja.pewnosc:.2f}) — przekazano do osoby."
    handler = obsluga[decyzja.sciezka]
    wynik = await handler(wiadomosc)
    return decyzja.sciezka, wynik


@dataclass(frozen=True, slots=True)
class RaportRownolegly:
    streszczenie: str
    ryzyka_prawne: str
    dane_finansowe: str


async def workflow_parallelization(
    dokument: str,
    *,
    analizuj_streszczenie: Callable[[str], Awaitable[str]],
    analizuj_ryzyka: Callable[[str], Awaitable[str]],
    analizuj_finanse: Callable[[str], Awaitable[str]],
) -> RaportRownolegly:
    """Wzorzec Parallelization (Sectioning): 3 niezależne wywołania równolegle w TaskGroup."""
    async def _wywolaj(fn: Callable[[str], Awaitable[str]]) -> str:
        return await fn(dokument)

    async with asyncio.TaskGroup() as grupa:
        t_streszczenie = grupa.create_task(_wywolaj(analizuj_streszczenie))
        t_ryzyka = grupa.create_task(_wywolaj(analizuj_ryzyka))
        t_finanse = grupa.create_task(_wywolaj(analizuj_finanse))
    return RaportRownolegly(
        streszczenie=t_streszczenie.result(),
        ryzyka_prawne=t_ryzyka.result(),
        dane_finansowe=t_finanse.result(),
    )


@dataclass(frozen=True, slots=True)
class WynikOptymalizacji:
    tekst_koncowy: str
    liczba_iteracji: int
    zaakceptowany: bool


async def workflow_evaluator_optimizer(
    zadanie: str,
    *,
    generator: Callable[[str, str | None], Awaitable[str]],
    ewaluator: Callable[[str], Awaitable[OcenaKrytyka]],
    max_iteracji: int = 3,
) -> WynikOptymalizacji:
    """Wzorzec Evaluator-Optimizer: pętla poprawy odpowiedzi z twardym limitem iteracji."""
    if max_iteracji < 1:
        raise ValueError("max_iteracji musi wynosić co najmniej 1.")

    poprzednie_uwagi: str | None = None
    ostatni_szkic = ""

    for iteracja in range(1, max_iteracji + 1):
        ostatni_szkic = await generator(zadanie, poprzednie_uwagi)
        ocena = await ewaluator(ostatni_szkic)
        if ocena.zaakceptowano:
            return WynikOptymalizacji(
                tekst_koncowy=ostatni_szkic,
                liczba_iteracji=iteracja,
                zaakceptowany=True,
            )
        poprzednie_uwagi = ocena.uwagi

    return WynikOptymalizacji(
        tekst_koncowy=ostatni_szkic,
        liczba_iteracji=max_iteracji,
        zaakceptowany=False,
    )
