# Weryfikacja — Moduł 10, Lekcja 3 (`03-pamiec-warstwowa-durable-execution-i-sandboxing.md`)

- **Data weryfikacji:** 2026-12-30
- **Środowisko:** macOS (`darwin/arm64`), `nix-shell shell.nix`
- **Wersje:** `Python 3.12.16`, `pydantic 2.14.4`, `ruff 0.17.8`, `mypy 2.5.0`, `pytest 9.2.0`

## Przebieg uruchomień (100% na żywo)

1. **`uv sync`:** `Resolved 18 packages in 3ms`, `Checked 16 packages`.
2. **`uv run ruff check .`:** `All checks passed!`.
3. **`uv run mypy .` (`strict = true`):** `Success: no issues found in 2 source files`.
4. **`uv run pytest -v`:** `3 passed in 0.02s` (pamięć semantyczna z wersjonowaniem i TTL + epizodyczna, Durable Execution z replay kroku 1 po symulowanym crashu, red-team obejścia blacklisty vs flagi izolacji Docker).
