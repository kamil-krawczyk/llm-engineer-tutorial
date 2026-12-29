# plik: 01-wzorce-workflow/test_wzorce_workflow.py
"""Testy deterministycznych wzorców workflow: Routing, Parallelization, Evaluator-Optimizer."""

from __future__ import annotations

import asyncio
import time

from wzorce_workflow import (
    DecyzjaRoutingu,
    OcenaKrytyka,
    workflow_evaluator_optimizer,
    workflow_parallelization,
    workflow_routing,
)


async def test_routing_eskaluje_przy_niskiej_pewnosci() -> None:
    async def klasyfikuj_pewnie(_: str) -> DecyzjaRoutingu:
        return DecyzjaRoutingu(sciezka="zwroty", pewnosc=0.92)

    async def klasyfikuj_niepewnie(_: str) -> DecyzjaRoutingu:
        return DecyzjaRoutingu(sciezka="zwroty", pewnosc=0.51)

    async def obsluz_zwrot(msg: str) -> str:
        return f"ZWROT_OK:{msg}"

    sciezka1, odp1 = await workflow_routing(
        "Chcę zwrócić towar", klasyfikuj_pewnie, {"zwroty": obsluz_zwrot}
    )
    assert sciezka1 == "zwroty"
    assert odp1 == "ZWROT_OK:Chcę zwrócić towar"

    sciezka2, _ = await workflow_routing(
        "Niejasna sprawa", klasyfikuj_niepewnie, {"zwroty": obsluz_zwrot}
    )
    assert sciezka2 == "eskalacja_czlowiek"


async def test_parallelization_wykonuje_trzy_analizy_rownolegle() -> None:
    async def powolna_analiza(etykieta: str) -> str:
        await asyncio.sleep(0.05)
        return etykieta

    t0 = time.perf_counter()
    raport = await workflow_parallelization(
        "Umowa B2B",
        analizuj_streszczenie=lambda _: powolna_analiza("STRESZCZENIE"),
        analizuj_ryzyka=lambda _: powolna_analiza("RYZYKA"),
        analizuj_finanse=lambda _: powolna_analiza("FINANSE"),
    )
    czas_s = time.perf_counter() - t0

    assert raport.streszczenie == "STRESZCZENIE"
    assert raport.ryzyka_prawne == "RYZYKA"
    assert raport.dane_finansowe == "FINANSE"
    # Sekwencyjnie trwałoby >= 0.15s; równolegle ok. 0.05s
    assert czas_s < 0.12


async def test_evaluator_optimizer_poprawia_szkic_i_szanuje_limit_iteracji() -> None:
    async def generator(_: str, uwagi: str | None) -> str:
        if uwagi is None:
            return "Szkic bez cytowania"
        return "Poprawiony szkic [1]"

    async def ewaluator(szkic: str) -> OcenaKrytyka:
        if "[1]" in szkic:
            return OcenaKrytyka(zaakceptowano=True)
        return OcenaKrytyka(zaakceptowano=False, uwagi="Dodaj cytowanie [1].")

    wynik = await workflow_evaluator_optimizer(
        "Napisz odpowiedź",
        generator=generator,
        ewaluator=ewaluator,
        max_iteracji=3,
    )
    assert wynik.zaakceptowany is True
    assert wynik.liczba_iteracji == 2
    assert wynik.tekst_koncowy == "Poprawiony szkic [1]"

    # Gdy ewaluator zawsze odrzuca, pętla MUSI zakończyć się po max_iteracji (zero nieskończoności!)
    async def wieczny_krytyk(_: str) -> OcenaKrytyka:
        return OcenaKrytyka(zaakceptowano=False, uwagi="Nadal źle.")

    limitowany = await workflow_evaluator_optimizer(
        "Trudne",
        generator=generator,
        ewaluator=wieczny_krytyk,
        max_iteracji=2,
    )
    assert limitowany.zaakceptowany is False
    assert limitowany.liczba_iteracji == 2
