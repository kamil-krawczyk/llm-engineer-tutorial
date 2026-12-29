# Weryfikacja — Moduł 9, Lekcja 2 (`02-agent-w-pydanticai.md`)

- **Data weryfikacji:** 2026-12-29
- **Środowisko:** macOS (`darwin/arm64`, Apple M4 Pro), `nix-shell shell.nix`
- **Wersje:** `Python 3.12.16`, `pydantic-ai-slim 2.85.0`, `pydantic 2.14.4`, `ruff 0.17.8`, `mypy 2.5.0`, `pytest 9.2.0`, `pytest-asyncio 1.5.0`

## Przebieg uruchomień (Faza 1 — na żywo na `FunctionModel` i `TestModel`)

1. **`uv sync`:** `Resolved 32 packages`, `Installed 29 packages in 63ms`.
2. **`uv run ruff check .`:** `All checks passed!`.
3. **`uv run mypy .` (`strict = true`):** `Success: no issues found in 2 source files`.
4. **`uv run pytest -v`:** `2 passed in 0.43s`.
5. **Test mutacyjny:** wyłączenie `if wymagana_rola not in ctx.deps.role:` → `FAILED` (wyciek poufnego opisu przy roli `support`) → `MUTATION KILLED OK`. Mutacja cofnięta.

## Punkty odroczone do Fazy 2 (`[TODO: LIVE-API]`)

- `API-09-01` w `TODO_LIVE_API.md`: porównanie wykonania agenta `PydanticAI` na żywo na OpenAI / Anthropic / Gemini.
