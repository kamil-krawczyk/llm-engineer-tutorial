# Weryfikacja — Moduł 4, Lekcja 1 (`01-trzy-frontier-sdk-i-multi-provider-routing.md`)

- **Data weryfikacji:** 2026-12-29
- **Środowisko:** macOS (`darwin/arm64`, Apple M4 Pro), `nix-shell shell.nix`
- **Wersje zainstalowanych SDK:**
  - `openai 3.76.1` (`httpx2 2.18.4`)
  - `anthropic 2.25.0` (`httpx2 2.18.4`)
  - `google-genai 3.12.0` (`httpx 0.29.0`)
  - `pydantic 2.14.4`, `respx 0.23.1`, `pytest-asyncio 1.5.0`, `ruff 0.17.8`, `mypy 2.5.0`, `pytest 9.2.0`

## Przebieg uruchomień (Faza 1 — na żywo na prawdziwych obiektach SDK)

1. **`uv sync`:** `Resolved 49 packages`, `Installed 46 packages in 105ms`.
2. **`uv run ruff check .`:** `All checks passed!`.
3. **`uv run mypy .` (`strict = true`):** `Success: no issues found in 2 source files` (zweryfikowano realne typy `anthropic 2.25.0` oraz migrację `openai`/`anthropic` na `httpx2`).
4. **`uv run pytest -v`:** `5 passed in 0.91s` (prawdziwa serializacja i parsowanie odpowiedzi OpenAI, Anthropic, Gemini `/v1/...`, fallback 429 → 503 → 200 oraz brak fallbacku przy HTTP 400).
5. **Test mutacyjny:** złapanie `BladTrwalyDostawcy` w pętli fallbacku `RouterLLM` → `FAILED test_multi_provider.py::test_router_nie_maskuje_bledu_400_fallbackiem` → `MUTATION KILLED OK`. Mutacja cofnięta.

## Punkty odroczone do Fazy 2 (`[TODO: LIVE-API]`)

- `API-04-01` w `TODO_LIVE_API.md`: realny test na 3 kluczach (`OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`) z pomiarem TTFT i kosztu.
