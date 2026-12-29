# plik: 01-vllm-load-tester/load_tester.py
"""Asynchroniczny load-tester serwerów OpenAI-compatible (vLLM / SGLang): TTFT, ITL, tok/s."""

from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass

import httpx


@dataclass(frozen=True, slots=True)
class WynikPojedynczegoZadania:
    ttft_ms: float
    srednie_itl_ms: float
    tokeny_wyjsciowe: int
    czas_calkowity_s: float


@dataclass(frozen=True, slots=True)
class RaportObciazenia:
    liczba_zadan: int
    wspolbieznosc: int
    ttft_p50_ms: float
    ttft_p95_ms: float
    srednie_itl_ms: float
    przepustowosc_tok_s: float


def _percentyl(wartosci: list[float], p: float) -> float:
    posortowane = sorted(wartosci)
    idx = min(len(posortowane) - 1, max(0, int((p / 100.0) * len(posortowane) - 1e-9)))
    return round(posortowane[idx], 2)


async def zmierz_pojedynczy_stream(
    klient: httpx.AsyncClient,
    url: str,
    model: str,
    prompt: str,
) -> WynikPojedynczegoZadania:
    """Wysyła strumieniowe żądanie SSE i mierzy dokładnie TTFT oraz średnie ITL."""
    start = time.perf_counter()
    czas_pierwszego_tokenu: float | None = None
    znaczniki_tokenow: list[float] = []

    async with klient.stream(
        "POST",
        url,
        json={
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "stream": True,
        },
    ) as resp:
        resp.raise_for_status()
        async for linia in resp.aiter_lines():
            if not linia.startswith("data: "):
                continue
            payload = linia.removeprefix("data: ").strip()
            if payload == "[DONE]":
                break
            dane = json.loads(payload)
            delta = dane["choices"][0].get("delta", {}).get("content", "")
            if delta:
                teraz = time.perf_counter()
                if czas_pierwszego_tokenu is None:
                    czas_pierwszego_tokenu = teraz
                znaczniki_tokenow.append(teraz)

    koniec = time.perf_counter()
    if czas_pierwszego_tokenu is None:
        raise RuntimeError("Strumień nie zwrócił ani jednego tokenu.")

    ttft_ms = (czas_pierwszego_tokenu - start) * 1000.0
    if len(znaczniki_tokenow) > 1:
        odstepy_ms = [
            (znaczniki_tokenow[i] - znaczniki_tokenow[i - 1]) * 1000.0
            for i in range(1, len(znaczniki_tokenow))
        ]
        sr_itl_ms = sum(odstepy_ms) / len(odstepy_ms)
    else:
        sr_itl_ms = 0.0

    return WynikPojedynczegoZadania(
        ttft_ms=round(ttft_ms, 2),
        srednie_itl_ms=round(sr_itl_ms, 2),
        tokeny_wyjsciowe=len(znaczniki_tokenow),
        czas_calkowity_s=max(koniec - start, 1e-6),
    )


async def uruchom_test_obciazeniowy(
    klient: httpx.AsyncClient,
    *,
    url: str,
    model: str,
    liczba_zadan: int,
    wspolbieznosc: int,
) -> RaportObciazenia:
    """Uruchamia N żądań z limitem równoległości (Semaphore) i wylicza p50/p95 TTFT oraz tok/s."""
    semafor = asyncio.Semaphore(wspolbieznosc)
    start_globalny = time.perf_counter()

    async def jedno(i: int) -> WynikPojedynczegoZadania:
        async with semafor:
            return await zmierz_pojedynczy_stream(klient, url, model, f"Zapytanie #{i}")

    wyniki = await asyncio.gather(*(jedno(i) for i in range(liczba_zadan)))
    czas_globalny_s = max(time.perf_counter() - start_globalny, 1e-6)

    wszystkie_ttft = [w.ttft_ms for w in wyniki]
    wszystkie_itl = [w.srednie_itl_ms for w in wyniki]
    suma_tokenow = sum(w.tokeny_wyjsciowe for w in wyniki)

    return RaportObciazenia(
        liczba_zadan=liczba_zadan,
        wspolbieznosc=wspolbieznosc,
        ttft_p50_ms=_percentyl(wszystkie_ttft, 50.0),
        ttft_p95_ms=_percentyl(wszystkie_ttft, 95.0),
        srednie_itl_ms=round(sum(wszystkie_itl) / len(wszystkie_itl), 2),
        przepustowosc_tok_s=round(suma_tokenow / czas_globalny_s, 1),
    )
