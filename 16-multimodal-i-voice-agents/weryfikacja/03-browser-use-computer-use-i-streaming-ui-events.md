# Weryfikacja — Moduł 16, Lekcja 3 (`03-browser-use-computer-use-i-streaming-ui-events.md`)

- **Data weryfikacji:** 2026-12-30
- **Środowisko:** macOS (`darwin/arm64`), `nix-shell shell.nix`
- **Wersje:** `Python 3.12.16`, `pydantic 2.14.4`, `ruff 0.17.8`, `mypy 2.5.0`, `pytest 9.2.0`

## Przebieg uruchomień (100% na żywo)

1. **`uv sync`:** `Resolved 18 packages in 4ms`, `Installed 16 packages`.
2. **`uv run ruff check .`:** `All checks passed!`.
3. **`uv run mypy .` (`strict = true`):** `Success: no issues found in 2 source files`.
4. **`uv run pytest -v`:** `3 passed in 0.24s` (sanityzacja A11y przed ukrytym DOM Prompt Injection, bramka HITL dla akcji finansowych, serializacja ramek SSE/AG-UI).
