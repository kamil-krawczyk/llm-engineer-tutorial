# Weryfikacja — Moduł 8, Lekcja 2 (`02-petla-tool-use-budzet-i-hitl.md`)

- **Data weryfikacji:** 2026-12-29
- **Środowisko:** macOS (`darwin/arm64`, Apple M4 Pro), `nix-shell shell.nix`
- **Wersje:** `Python 3.12.16`, `pydantic 2.14.4`, `ruff 0.17.8`, `mypy 2.5.0`, `pytest 9.2.0`

## Przebieg uruchomień (Faza 1 — na żywo)

1. **`uv sync`:** `Resolved 18 packages in 5ms`, `Installed 16 packages in 22ms`.
2. **`uv run ruff check .`:** `All checks passed!`.
3. **`uv run mypy .` (`strict = true`):** `Success: no issues found in 2 source files`.
4. **`uv run pytest -v`:** `2 passed in 0.23s` (samonaprawa błędnego argumentu, pauza i wznowienie HITL, idempotentność zwrotu, bezpieczniki `max_koszt_usd` i `max_krokow`).
5. **Test mutacyjny:** wyłączenie sprawdzania `klucz_idempotentnosci` → `FAILED` (`assert ['ORD-1024', 'ORD-1024'] == ['ORD-1024']`) → `MUTATION KILLED OK`. Mutacja cofnięta.

## Punkty odroczone do Fazy 2 (`[TODO: LIVE-API]`)

- `API-08-01` w `TODO_LIVE_API.md`: przebieg pętli Tool Use na żywo na OpenAI / Anthropic / Gemini.
