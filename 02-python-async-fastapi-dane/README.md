# Moduł 2: Asynchroniczny Python produkcyjny — GIL, `asyncio`, `httpx`, `FastAPI` (SSE), `numpy`/`pandas`

W tym module przechodzisz od pojedynczego skryptu do prawdziwej inżynierii usług AI. Dla programisty Go największym źródłem błędów w Pythonie jest model współbieżności: zamiast wielowątkowego harmonogramu goroutines (*M:N scheduler*) Python używa jednowątkowej pętli zdarzeń `asyncio` współistniejącej z globalną blokadą interpretera (GIL). Zrozumiesz, jak jedno nieostrożne wywołanie blokujące zamraża cały serwer `FastAPI`, jak bezpiecznie ograniczać równoległość wywołań LLM semaforem i ponawiać błędy `429`/`5xx`, jak przerywać strumień SSE po rozłączeniu klienta oraz jak przyspieszać obliczenia na wektorach 85× dzięki wektoryzacji w `numpy`.

## Spis lekcji

1. [GIL, `asyncio`, odporny klient `httpx`, `tenacity` i testy `respx`](01-gil-asyncio-i-httpx-respx.md)
2. [Produkcyjny serwer `FastAPI`: `lifespan`, SSE i detekcja rozłączenia klienta](02-fastapi-sse-i-rozlaczenia.md)
3. [Matematyka wektorów w `numpy` (wektoryzacja vs pętla) i analiza ewaluacji w `pandas`](03-numpy-pandas-wektory-i-ewaluacje.md)

## Tabela pokrycia planu

| Punkt planu (`PLAN_TUTORIALI_LLM_ENGINEER.md`) | Lekcja i sekcja |
| :--- | :--- |
| 2.1 GIL i pętla zdarzeń `asyncio` vs goroutines, blokowanie pętli, `TaskGroup`, `Semaphore`, `to_thread`, `CancelledError` | [Lekcja 1 — sekcje 1 i 2](01-gil-asyncio-i-httpx-respx.md#1-gil-i-pętla-zdarzeń-asyncio-kontra-goroutines-w-go) |
| 2.2 Klient HTTP `httpx` (`AsyncClient`, pooling, `aiter_lines`), `tenacity` (backoff+jitter tylko na 429/5xx), testy `respx` | [Lekcja 1 — sekcje 3 i 4](01-gil-asyncio-i-httpx-respx.md#3-klient-httpx-connection-pooling-i-inteligentny-retry-w-tenacity) |
| 2.3 Produkcyjny `FastAPI`: `lifespan`, DI, `Pydantic v2`, SSE, `request.is_disconnected()`, strukturalne logowanie JSON | [Lekcja 2 — sekcje 1, 2 i 3](02-fastapi-sse-i-rozlaczenia.md#1-cykl-życia-lifespan-dependency-injection-i-pułapka-pep-563) |
| 2.4 `numpy` (`ndarray`, `shape`, `dtype`, *broadcasting*, ręczne podobieństwo kosinusowe, benchmark vs pętla) i `pandas` (JSONL/Parquet, analiza ewaluacji) | [Lekcja 3 — sekcje 1, 2 i 3](03-numpy-pandas-wektory-i-ewaluacje.md#1-jak-działa-ndarray-w-pamięci-i-dlaczego-bije-pętlę-pythona-85-krotnie) |

## Weryfikacja modułu (100% na żywo)

```bash
cd llm-engineer-tutorial
nix-shell shell.nix --run '
  for d in 01-async-httpx 02-fastapi-sse 03-numpy-pandas; do
    (cd 02-python-async-fastapi-dane/code/$d && uv sync && uv run ruff check . && uv run mypy . && uv run pytest -v) || exit 1
  done
'
```

Dzienniki weryfikacji:
- [weryfikacja/01-gil-asyncio-i-httpx-respx.md](weryfikacja/01-gil-asyncio-i-httpx-respx.md)
- [weryfikacja/02-fastapi-sse-i-rozlaczenia.md](weryfikacja/02-fastapi-sse-i-rozlaczenia.md)
- [weryfikacja/03-numpy-pandas-wektory-i-ewaluacje.md](weryfikacja/03-numpy-pandas-wektory-i-ewaluacje.md)

---

[← Moduł 1: Python, Pydantic v2 i pytest](../01-python-podstawy-i-pydantic/README.md) | [Moduł 3: Fundamenty LLM dla AI Engineera →](../03-fundamenty-llm-dla-ai-engineera/README.md) | [Spis treści kursu](../README.md)
