# Weryfikacja — Moduł 8, Lekcja 1 (`01-wzorce-workflow-vs-agenty.md`)

- **Data weryfikacji:** 2026-12-29
- **Środowisko:** macOS (`darwin/arm64`, Apple M4 Pro), `nix-shell shell.nix`
- **Wersje:** `Python 3.12.16`, `pydantic 2.14.4`, `pytest-asyncio 1.5.0`, `ruff 0.17.8`, `mypy 2.5.0`, `pytest 9.2.0`

## Przebieg uruchomień (100% na żywo)

1. **`uv sync`:** `Resolved 19 packages in 109ms`, `Installed 17 packages in 22ms`.
2. **`uv run ruff check .`:** `All checks passed!`.
3. **`uv run mypy .` (`strict = true`):** `Success: no issues found in 2 source files`.
4. **`uv run pytest -v`:** `3 passed in 0.27s` (Routing z progiem pewności, Parallelization w `TaskGroup` < 0.12s dla 3×0.05s, Evaluator-Optimizer z twardym limitem iteracji).
5. **Test mutacyjny:** wyłączenie progu pewności (`if False:`) → `FAILED test_wzorce_workflow.py::test_routing_eskaluje_przy_niskiej_pewnosci` → `MUTATION KILLED OK`. Mutacja cofnięta.

## Punkty odroczone do Fazy 2

Brak — lekcja zweryfikowana w 100% na żywo.
