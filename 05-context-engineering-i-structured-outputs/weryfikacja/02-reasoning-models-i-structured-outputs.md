# Weryfikacja — Moduł 5, Lekcja 2 (`02-reasoning-models-i-structured-outputs.md`)

- **Data weryfikacji:** 2026-12-29
- **Środowisko:** macOS (`darwin/arm64`, Apple M4 Pro), `nix-shell shell.nix`
- **Wersje:** `Python 3.12.16`, `openai 3.76.1`, `httpx2 2.18.4`, `pydantic 2.14.4`, `ruff 0.17.8`, `mypy 2.5.0`, `pytest 9.2.0`, `pytest-asyncio 1.5.0`

## Przebieg uruchomień (Faza 1 — na żywo na prawdziwym `openai` SDK)

1. **`uv sync`:** `Resolved 29 packages in 213ms`, `Installed 26 packages in 57ms`.
2. **`uv run ruff check .`:** `All checks passed!`.
3. **`uv run mypy .` (`strict = true`):** `Success: no issues found in 2 source files` (z oficjalnymi typami `ResponseFormatJSONSchema` i `ChatCompletion*MessageParam`, zero `# type: ignore`).
4. **`uv run pytest -v`:** `4 passed in 0.89s`.
5. **Test mutacyjny:** wyłączenie gałęzi `finish_reason == "length"` → `FAILED test_structured_client.py::test_wykrywa_uciecie_odpowiedzi_finish_reason_length` (`ValidationError: EOF while parsing a string` zamiast `BladUcieciaOdpowiedzi`) → `MUTATION KILLED OK`. Mutacja cofnięta.

## Punkty odroczone do Fazy 2 (`[TODO: LIVE-API]`)

- `API-05-01` w `TODO_LIVE_API.md`: benchmark *Structured Outputs* i budżetów *Reasoning* na żywo u 3 dostawców.
