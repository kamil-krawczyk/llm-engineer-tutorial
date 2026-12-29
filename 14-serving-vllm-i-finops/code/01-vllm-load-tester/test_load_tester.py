# plik: 01-vllm-load-tester/test_load_tester.py
"""Testy load-testera vLLM/SGLang na deterministycznym strumieniu SSE (httpx.MockTransport)."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator

import httpx

from load_tester import uruchom_test_obciazeniowy


class _MockSSEStream(httpx.AsyncByteStream):
    """Symuluje serwer vLLM z kontrolowanym czasem prefill (TTFT) i dekodowania (ITL)."""

    def __init__(self, ttft_s: float, itl_s: float, tokeny: list[str]) -> None:
        self._ttft_s = ttft_s
        self._itl_s = itl_s
        self._tokeny = tokeny

    async def __aiter__(self) -> AsyncIterator[bytes]:
        await asyncio.sleep(self._ttft_s)
        for idx, tok in enumerate(self._tokeny):
            if idx > 0:
                await asyncio.sleep(self._itl_s)
            chunk = json.dumps({"choices": [{"delta": {"content": tok}}]})
            yield f"data: {chunk}\n\n".encode()
        yield b"data: [DONE]\n\n"

    async def aclose(self) -> None:
        return None


async def test_load_tester_mierzy_ttft_itl_i_throughput_rownolegle() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/chat/completions"
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            stream=_MockSSEStream(ttft_s=0.02, itl_s=0.005, tokeny=["A", "B", "C", "D"]),
        )

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as klient:
        raport = await uruchom_test_obciazeniowy(
            klient,
            url="http://vllm.local/v1/chat/completions",
            model="qwen3-8b-fp8",
            liczba_zadan=6,
            wspolbieznosc=3,
        )

    assert raport.liczba_zadan == 6
    assert raport.wspolbieznosc == 3
    assert raport.ttft_p50_ms >= 15.0
    assert raport.ttft_p95_ms >= raport.ttft_p50_ms
    assert raport.srednie_itl_ms >= 3.0
    # 6 zadań * 4 tokeny = 24 tokeny w ~0.07s -> throughput wyraźnie > 100 tok/s
    assert raport.przepustowosc_tok_s > 100.0
