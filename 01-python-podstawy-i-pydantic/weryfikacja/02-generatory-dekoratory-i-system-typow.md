# Weryfikacja — Moduł 1, Lekcja 2 (`02-generatory-dekoratory-i-system-typow.md`)

- **Data weryfikacji:** 2026-12-29
- **Środowisko:** macOS (`darwin/arm64`, Apple M4 Pro), `nix-shell shell.nix`
- **Wersje:** `Python 3.12.16`, `uv 0.13.13`, `ruff 0.17.8`, `mypy 2.5.0`, `pytest 9.2.0`

## Przebieg uruchomień (100% na żywo)

1. **`uv sync`:** `Resolved 14 packages in 4ms`, `Installed 12 packages in 16ms`.
2. **`uv run ruff check .`:** `All checks passed!` (po migracji `Generic[T]` na PEP 695 `class WynikLLM[T]` i `def zmierz_czas[**P, R]` zgodnie z regułą `UP046`).
3. **`uv run mypy .` (`strict = true`):** `Success: no issues found in 2 source files`.
4. **`uv run pytest -v`:** `4 passed in 0.25s`.
5. **Benchmark `tracemalloc` (`uv run python strumien_i_protokoly.py`, 20 000 wierszy JSONL):**
   - Generator: `23.5 KiB`
   - Lista: `10097.6 KiB`
   - Redukcja szczytowego RAM: `429.8x`
6. **Test mutacyjny:** usunięcie `@functools.wraps(funkcja)` → `FAILED test_strumien_i_protokoly.py::test_dekorator_zachowuje_metadane_i_rejestruje_czas (AssertionError: assert 'owijka' == 'policz_sume')` → `MUTATION KILLED OK`. Mutacja cofnięta.

## Punkty odroczone do Fazy 2

Brak — lekcja zweryfikowana w 100% na żywo.
