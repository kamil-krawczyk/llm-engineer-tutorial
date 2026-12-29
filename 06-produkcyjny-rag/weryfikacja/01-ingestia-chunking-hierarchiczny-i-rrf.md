# Weryfikacja — Moduł 6, Lekcja 1 (`01-ingestia-chunking-hierarchiczny-i-rrf.md`)

- **Data weryfikacji:** 2026-12-29
- **Środowisko:** macOS (`darwin/arm64`, Apple M4 Pro), `nix-shell shell.nix`
- **Wersje:** `Python 3.12.16`, `numpy 2.6.0`, `pydantic 2.14.4`, `ruff 0.17.8`, `mypy 2.5.0`, `pytest 9.2.0`

## Przebieg uruchomień (100% na żywo)

1. **`uv sync`:** `Resolved 19 packages in 161ms`, `Installed 17 packages in 31ms`.
2. **`uv run ruff check .`:** `All checks passed!`.
3. **`uv run mypy .` (`strict = true`):** `Success: no issues found in 2 source files`.
4. **`uv run pytest -v`:** `2 passed in 0.31s` (atomowość tabel w chunkingu *parent-child*, kontekst nagłówków, ręczny BM25 + Dense + RRF wygrywający dla `ERR_409_LOCK`).
5. **Test mutacyjny:** usunięcie stałej wygładzania `k` w RRF (`1.0 / pozycja`) → `FAILED test_rag_pipeline.py::test_hybryda_rrf_ratuje_wyszukiwanie_kodu_bledu_err_409_lock (Obtained: 1.5, Expected: 0.03252)` → `MUTATION KILLED OK`. Mutacja cofnięta.

## Punkty odroczone do Fazy 2

Brak — cała logika zweryfikowana w 100% na żywo.
