# Weryfikacja — Moduł 7, Lekcja 3 (`03-agentic-rag-i-kiedy-graphrag.md`)

- **Data weryfikacji:** 2026-12-30
- **Środowisko:** macOS (`darwin/arm64`), `nix-shell shell.nix`
- **Wersje:** `Python 3.12.16`, `pydantic 2.14.4`, `ruff 0.17.8`, `mypy 2.5.0`, `pytest 9.2.0`

## Przebieg uruchomień (100% na żywo)

1. **`uv sync`:** `Resolved 18 packages in 5ms`, `Installed 16 packages in 19ms`.
2. **`uv run ruff check .`:** `All checks passed!`.
3. **`uv run mypy .` (`strict = true`):** `Success: no issues found in 2 source files`.
4. **`uv run pytest -v`:** `4 passed in 0.23s` (łączenie źródeł RAG + SQL, odmowa `insufficient_evidence` przy słabym dokumencie, limit `max_krokow`, heurystyka ADR dla GraphRAG).

## Punkty odroczone do Fazy 2

Brak dla logiki deterministycznej — pełny przepływ live łączy się z wpisami `API-06-01` i `API-07-01`.
