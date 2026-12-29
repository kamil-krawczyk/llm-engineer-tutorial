---
id: 12-01-vllm-pagedattention-continuous-batching-i-load-test
title: vLLM / SGLang pod spodem: PagedAttention, Continuous Batching i load-testing
difficulty: zaawansowany
section: Część VI — Fine-tuning, Serving GPU i Multimodalność / Voice
prerequisites:
  - 13-finetuning-destylacja-chmura/02-sft-lora-dpo-openai-i-modal.md
---

# 1. vLLM / SGLang pod spodem: PagedAttention, Continuous Batching i load-testing

## Informacje o module

- **Poziom trudności:** zaawansowany.
- **Wymagania wstępne:** [Moduł 2: `asyncio` i `httpx`](../02-python-async-fastapi-dane/README.md) oraz [Moduł 13: Fine-tuning i Destylacja](../13-finetuning-destylacja-chmura/README.md). Nie potrzebujesz lokalnego GPU NVIDIA — load-tester zweryfikujesz na żywo przeciwko deterministycznemu strumieniowi SSE, a benchmark na realnym GPU (L4/A10G/A100) zaplanujemy w Fazie 2 (`[TODO: LIVE-API]`).
- **Cele nauki:** po tej lekcji będziesz potrafić:
  1. Wyjaśnić, jak **PagedAttention**, **Continuous Batching** i **Prefix Caching** rozwiązują wąskie gardła VRAM i przepustowości w `vLLM` oraz `SGLang`.
  2. Dobrać kwantyzację serwerową (`FP8` na Ada/Hopper vs `AWQ` na starszych GPU) oraz policzyć budżet pamięci VRAM dla wag i KV Cache.
  3. Zbudować asynchroniczny load-tester mierzący **TTFT** (*Time To First Token*), **ITL** (*Inter-Token Latency*) i łączną przepustowość (**tok/s**) pod rosnącą współbieżnością.

W lokalnych eksperymentach pojedynczego użytkownika (jak w `slm-tutorial`) często uruchamia się model dla jednego żądania naraz. Na produkcji, gdy do serwera GPU uderza jednocześnie 30 lub 50 użytkowników, naiwny serwer oparty na czystym `transformers.generate()` załamuje się po kilku sekundach: pamięć karty graficznej (VRAM) kończy się przez fragmentację **KV Cache**, a szybkie pytania czekają w kolejce za jednym użytkownikiem generującym długi esej. Z tego powodu produkcyjny serving modeli open-weight opiera się dzisiaj niemal wyłącznie na wyspecjalizowanych silnikach inferencji, takich jak **`vLLM`** oraz **`SGLang`**.

## 1. PagedAttention, Continuous Batching i Prefix Caching pod spodem

Podczas generowania odpowiedzi model transformer zapisuje pośrednie wektory kluczy i wartości uwagi (*Key-Value Cache*, w skrócie **KV Cache**) dla każdego przetworzonego tokenu, żeby nie przeliczać całej historii od nowa przy kolejnym słowie. W starych silnikach serwer musiał z góry zarezerwować ciągły blok pamięci VRAM dla maksymalnej długości kontekstu każdego żądania (np. 32 768 tokenów), mimo że większość odpowiedzi kończyła się po 300 tokenach. W efekcie **60% do 80% drogiego VRAM-u leżało puste**, marnując się na wewnętrzną i zewnętrzną fragmentację!

**PagedAttention** (zaprojektowane w `vLLM`) przeniosło na kartę GPU pomysł znany z pamięci wirtualnej systemów operacyjnych: dzieli KV Cache każdego żądania na małe, stałej wielkości **strony (bloki)** (np. po 16 tokenów) rozmieszczone w dowolnych wolnych miejscach VRAM-u i spina je tablicą stron (*block table*). Pamięć jest przydzielana na bieżąco, strona po stronie, więc zmarnowana pamięć spada poniżej 4%, co od razu pozwala upchnąć 3–5× więcej równoległych użytkowników na tej samej karcie GPU.

Drugim filarem jest **Continuous Batching** (zwane też *iteration-level scheduling*). W statycznym wsadowaniu (*static batching*), jeśli wrzucisz do jednego batcha 8 zapytań i 7 z nich skończy się po 50 tokenach, a ósme generuje 1000 tokenów, 7 slotów GPU kręci się na pusto przez pozostałe 950 kroków. Continuous Batching podejmuje decyzję planisty **po każdym pojedynczym tokenie**: jak tylko jedno żądanie wyemituje token `EOS`, jego slot natychmiast przejmuje nowe żądanie czekające w kolejce.

Trzecim filarem jest **Automatic Prefix Caching** (w `SGLang` realizowane jeszcze agresywniej przez drzewo prefiksów *RadixAttention*): jeśli wszyscy użytkownicy korzystają z tego samego 2000-tokenowego promptu systemowego albo zestawu definicji narzędzi MCP, serwer oblicza jego KV Cache tylko **raz** i współdzieli te same strony pamięci między wszystkimi równoległymi żądaniami. Obcina to zarówno zużycie VRAM, jak i czas **TTFT** (*Time To First Token*, czyli fazę *prefill*) nawet o 70–90%.

A ile pamięci VRAM potrzeba w praktyce? Policzmy konkretny przykład dla modelu klasy **8B** na karcie **24 GB VRAM** (NVIDIA L4 lub A10G):
- W pełnej precyzji `BF16` (2 bajty na parametr) same wagi zajmują `8 × 2 = 16 GB`, zostawiając zaledwie ~6 GB na KV Cache (po odliczeniu narzutu CUDA).
- Po kwantyzacji serwerowej **`FP8`** (natywnie wspieranej sprzętowo na kartach Ada/L4 i Hopper/H100 — 1 bajt na parametr) wagi zajmują tylko **~8,5 GB**, co uwalnia ponad **13 GB VRAM** na KV Cache bez zauważalnego spadku jakości na benchmarkach! Na starszych kartach bez rdzeni FP8 (np. A10G / A100) standardem jest 4-bitowa kwantyzacja **`AWQ`** (~5 GB na wagi).

## 2. Wdrożenie `vLLM` i skrypt obciążeniowy (TTFT / ITL / tok/s)

Wystawienie modelu w `vLLM` udostępnia w pełni kompatybilny endpoint OpenAI (`/v1/chat/completions`), więc cała twoja warstwa kliencka z Modułu 4 działa bez zmian — podmieniasz wyłącznie `base_url`:

```bash
docker run --gpus all -p 8000:8000 \
  vllm/vllm-openai:latest \
  --model Qwen/Qwen2.5-7B-Instruct \
  --quantization fp8 \
  --enable-prefix-caching \
  --gpu-memory-utilization 0.90 \
  --max-model-len 16384
```

Zanim wpuścisz ruch produkcyjny na taki serwer, musisz zmierzyć trzy twarde metryki przy rosnącej współbieżności (np. 1, 10 i 50 równoległych użytkowników):
- **TTFT (Time To First Token):** czas od wysłania żądania HTTP do odebrania pierwszego niepustego kawałka tekstu w strumieniu SSE. Dla czatu interaktywnego celujemy w `p95 < 500–800 ms`.
- **ITL (Inter-Token Latency):** średni odstęp między kolejnymi tokenami w strumieniu. Człowiek czyta w tempie ~5–8 tokenów/s (~125–200 ms/tok), więc `ITL < 50 ms` (> 20 tok/s per użytkownik) daje wrażenie natychmiastowej płynności.
- **Throughput (łączna przepustowość w tok/s):** suma wszystkich tokenów wygenerowanych przez serwer podzielona przez całkowity czas testu — kluczowa metryka dla zadań wsadowych i wyliczenia kosztu na milion tokenów.

Spójrz na nasz asynchroniczny load-tester w [load_tester.py](code/01-vllm-load-tester/load_tester.py). Używamy `asyncio.Semaphore(wspolbieznosc)` do precyzyjnej kontroli liczby równoległych połączeń, strumieniowego parsera SSE z `httpx.AsyncClient.stream(...)` oraz zegara monotonicznego `time.perf_counter()`.

```python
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
```

W [test_load_tester.py](code/01-vllm-load-tester/test_load_tester.py) testujemy nasz load-tester na żywo przeciwko symulowanemu strumieniowi SSE (`httpx.MockTransport`), weryfikując poprawność obliczeń TTFT, ITL i przepustowości.

```python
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
```

> **[TODO: LIVE-API]** (`API-13-01` w [TODO_LIVE_API.md](../TODO_LIVE_API.md)): W Fazie 1 zweryfikowaliśmy poprawność load-testera i obliczeń metryk SSE (wraz z testem mutacyjnym). W Fazie 2 uruchomimy ten sam skrypt przeciwko realnemu kontenerowi `vLLM` na GPU (L4/A10G) dla współbieżności 1, 10 i 50 i zanotujemy rzeczywiste krzywe degradacji TTFT/ITL.

## Ćwiczenia

1. **Pula połączeń `httpx`:** W produkcyjnym teście przy `wspolbieznosc=50` domyślne limity `httpx.Limits(max_connections=100, max_keepalive_connections=20)` mogą powodować zamykanie i ponowne otwieranie gniazd TCP. Jak skonfigurujesz `httpx.AsyncClient`, aby uniknąć narzutu TCP handshake przy 50 równoległych użytkownikach?
2. **Diagnoza wąskiego gardła GPU:** Podczas testu `vLLM` przy 1 użytkowniku masz `TTFT = 120 ms` i `ITL = 18 ms`. Przy 40 użytkownikach `ITL` rośnie łagodnie do `32 ms`, ale `TTFT p95` wystrzeliwuje do `4200 ms`, a w logach `vLLM` pojawia się rosnąca liczba `Pending requests` oraz ostrzeżenie `KV cache usage: 99.8%`. Co się stało i jakie trzy parametry konfiguracji `vLLM` sprawdzisz w pierwszej kolejności?

<details><summary>Rozwiązania referencyjne</summary>

1. Przekaż jawnie `limits=httpx.Limits(max_connections=wspolbieznosc + 10, max_keepalive_connections=wspolbieznosc)` oraz odpowiedni `timeout=httpx.Timeout(60.0, connect=5.0)`.
2. Wykorzystanie KV Cache dobiło do 100% — `vLLM` zaczął kolejkować nowe żądania (stąd skok `TTFT` do 4,2 s), a część aktywnych sekwencji mogła zostać wywłaszczona (*preempted*). Trzy dźwignie naprawcze: (1) włączenie `--enable-prefix-caching`, jeśli żądania dzielą wspólny prompt systemowy; (2) zmniejszenie `--max-model-len` z niepotrzebnych 128k do realnego maksimum aplikacji (np. 16k) oraz kwantyzacja wag do `FP8`/`AWQ` (lub kwantyzacja samego KV Cache `--kv-cache-dtype fp8`), żeby zwolnić VRAM; (3) dołożenie drugiej repliki GPU za load balancerem.

</details>

## Ściągawka

| Technika w `vLLM` / `SGLang` | Problem, który rozwiązuje | Efekt na produkcji |
| :--- | :--- | :--- |
| **PagedAttention** | Fragmentacja 60–80% VRAM przez ciągły KV Cache | 3–5× więcej równoległych sesji na tej samej karcie GPU |
| **Continuous Batching** | Puste sloty w statycznym batchu | Wyższy throughput (`tok/s`) i niższe kolejki |
| **Prefix Caching / RadixAttention** | Ponowne liczenie tego samego promptu systemowego | Do 70–90% niższy TTFT i mniejsze zużycie VRAM |
| **Kwantyzacja `FP8` / `AWQ`** | Wagi `BF16` zajmują zbyt dużo pamięci | 2–4× mniejsze wagi, więcej miejsca na KV Cache |

## Podsumowanie

1. Produkcyjny serving modeli open-weight wymaga silnika z **PagedAttention** i **Continuous Batching** (`vLLM` / `SGLang`), w przeciwnym razie VRAM ulega fragmentacji już przy kilku równoległych użytkownikach.
2. Wydajność serwera mierzymy zawsze trzema metrykami naraz (**TTFT p95**, **ITL** i **throughput tok/s**) pod realną współbieżnością, a nie jednym zapytaniem na sekundę.
3. Kwantyzacja `FP8`/`AWQ` i *Prefix Caching* są najtańszymi dźwigniami skalowania pojemności karty GPU przed zakupem kolejnej maszyny.

---

**Poprzednia lekcja:** [Moduł 13, Lekcja 2: SFT / LoRA, DPO / GRPO oraz zadania w OpenAI Fine-Tuning API i Modal](../13-finetuning-destylacja-chmura/02-sft-lora-dpo-openai-i-modal.md) · **Następna lekcja:** [2. Semantic Cache, Multi-Tenant Rate Limiting i FinOps Build vs Buy TCO](02-semantic-cache-rate-limiting-i-finops-tco.md) · [Spis treści modułu](README.md) · [Spis treści serii](../README.md)
