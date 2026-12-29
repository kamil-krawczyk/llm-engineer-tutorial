# Weryfikacja — Moduł 2, Lekcja 3 (`03-numpy-pandas-wektory-i-ewaluacje.md`)

- **Data weryfikacji:** 2026-12-29
- **Środowisko:** macOS (`darwin/arm64`, Apple M4 Pro), `nix-shell shell.nix`
- **Wersje:** `Python 3.12.16`, `uv 0.13.13`, `numpy 2.6.0`, `pandas 3.1.2`, `pandas-stubs 3.1.2.261202`, `pyarrow 27.0.0`, `ruff 0.17.8`, `mypy 2.5.0`, `pytest 9.2.0`

## Przebieg uruchomień (100% na żywo)

1. **`uv sync`:** `Resolved 20 packages in 283ms`, `Installed 18 packages in 67ms`.
2. **`uv run ruff check .`:** `All checks passed!`.
3. **`uv run mypy .` (`strict = true`):** `Success: no issues found in 2 source files`.
4. **`uv run pytest -v`:** `3 passed in 0.24s` (0 warningów, z `filterwarnings = ["error::RuntimeWarning"]`).
5. **Benchmark `uv run python wektory_i_ewaluacja.py` (macierz 5 000 × 768 `float32`):**
   - Czysta pętla Pythona: `147.82 ms`
   - Wektoryzacja NumPy: `1.73 ms`
   - Przyspieszenie: `85.6x`
6. **Test mutacyjny:** usunięcie `np.where(normy_d == 0.0, 1.0, normy_d)` → `FAILED test_wektory_i_ewaluacja.py::test_numpy_zgodny_z_petla_i_obsluguje_wektor_zerowy (RuntimeWarning: invalid value encountered in divide)` → `MUTATION KILLED OK`. Mutacja cofnięta.

## Punkty odroczone do Fazy 2

Brak — lekcja zweryfikowana w 100% na żywo.
