# Weryfikacja — Moduł 9, Lekcja 3 (`03-langgraph-pamiec-i-sandboxing.md`)

- **Data weryfikacji:** 2026-12-30 (aktualizacja v2)
- **Środowisko:** macOS (`darwin/arm64`), `nix-shell shell.nix`
- **Wersje:** `Python 3.12.16`, `langgraph 1.3.6`, `langgraph-checkpoint-sqlite 3.2.0`, `pydantic 2.14.4`, `ruff 0.17.8`, `mypy 2.5.0`, `pytest 9.2.0`

## Przebieg uruchomień (100% na żywo)

1. **`uv sync`:** `Resolved 54 packages`, `Installed 51 packages`.
2. **`uv run ruff check .`:** `All checks passed!`.
3. **`uv run mypy .` (`strict = true`):** `Success: no issues found in 2 source files`.
4. **`uv run pytest -v`:** `3 passed in 0.63s` (przeżycie pełnego restartu procesu przez `SqliteSaver` + `interrupt()`/`Command(resume=True)`, ścieżka odrzucenia `Command(resume=False)`, ścieżka automatyczna bez pauzy).

## Punkty odroczone do Fazy 2

Brak — trwały checkpointing na dysku (`SqliteSaver`) zweryfikowany w 100% na żywo.
