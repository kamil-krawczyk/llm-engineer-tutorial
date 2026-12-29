# plik: 01-async-httpx/test_klient_async.py
"""Deterministyczne testy asynchroniczne w pytest-asyncio + respx."""

from __future__ import annotations

import asyncio

import httpx
import pytest
import respx

from klient_async import (
    BladTrwalyAPI,
    OdpornyKlientLLM,
    policz_cpu_bez_blokowania_petli,
)


@respx.mock
async def test_retry_na_429_i_503_zakonczony_sukcesem() -> None:
    trasa = respx.post("https://api.example.test/v1/complete").mock(
        side_effect=[
            httpx.Response(429, json={"error": "rate_limit"}),
            httpx.Response(503, json={"error": "overloaded"}),
            httpx.Response(200, json={"text": "odpowiedź po ponowieniu"}),
        ]
    )

    async with OdpornyKlientLLM(
        "https://api.example.test",
        max_prob=3,
        bazowe_opoznienie_s=0.005,
    ) as klient:
        wynik = await klient.zapytaj("Cześć")

    assert wynik == "odpowiedź po ponowieniu"
    assert trasa.call_count == 3


@respx.mock
async def test_nie_ponawia_bledu_400() -> None:
    trasa = respx.post("https://api.example.test/v1/complete").mock(
        return_value=httpx.Response(400, text="invalid_schema")
    )

    async with OdpornyKlientLLM(
        "https://api.example.test",
        max_prob=4,
        bazowe_opoznienie_s=0.005,
    ) as klient:
        with pytest.raises(BladTrwalyAPI, match="HTTP 400"):
            await klient.zapytaj("zły payload")

    # Krytyczne: błąd 400 nigdy nie wolno ponawiać!
    assert trasa.call_count == 1


@respx.mock
async def test_semafor_ogranicza_rownoleglosc_do_pieciu() -> None:
    aktywne = 0
    maks_aktywne = 0

    async def obsluz(request: httpx.Request) -> httpx.Response:
        nonlocal aktywne, maks_aktywne
        aktywne += 1
        maks_aktywne = max(maks_aktywne, aktywne)
        await asyncio.sleep(0.02)
        aktywne -= 1
        return httpx.Response(200, json={"text": f"ok:{request.content.decode()}"})

    respx.post("https://api.example.test/v1/complete").mock(side_effect=obsluz)

    prompty = [f"pytanie-{i}" for i in range(15)]
    async with OdpornyKlientLLM("https://api.example.test", max_rownoleglych=5) as klient:
        wyniki = await klient.zapytaj_wszystkie(prompty)

    assert len(wyniki) == 15
    assert [w.indeks for w in wyniki] == list(range(15))
    assert maks_aktywne <= 5
    assert maks_aktywne >= 2


@respx.mock
async def test_streaming_sse_linia_po_linii() -> None:
    cialo = "data: Ala\n\ndata:  ma\n\ndata:  kota\n\ndata: [DONE]\n\n"
    respx.post("https://api.example.test/v1/stream").mock(
        return_value=httpx.Response(200, text=cialo)
    )

    async with OdpornyKlientLLM("https://api.example.test") as klient:
        fragmenty = [f async for f in klient.strumieniuj_linie("test")]

    assert "".join(fragmenty) == "Ala ma kota"


async def test_to_thread_nie_blokuje_petli_zdarzen() -> None:
    wynik_cpu, ticki = await asyncio.gather(
        policz_cpu_bez_blokowania_petli(20_000),
        asyncio.sleep(0.01, result="petla_zyje"),
    )
    assert wynik_cpu > 0
    assert ticki == "petla_zyje"
