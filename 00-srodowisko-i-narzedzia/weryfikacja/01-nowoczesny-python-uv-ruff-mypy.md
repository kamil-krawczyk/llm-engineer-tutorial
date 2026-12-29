# Weryfikacja — Moduł 0, Lekcja 1 (`01-nowoczesny-python-uv-ruff-mypy.md`)

- **Data weryfikacji:** 2026-12-29
- **Środowisko:** macOS (`darwin/arm64`, Apple M4 Pro), `nix-shell shell.nix`
- **Wersje narzędzi i paczek:**
  - `Python 3.12.16`
  - `uv 0.13.13 (aarch64-apple-darwin)`
  - `ruff 0.17.8`
  - `mypy 2.5.0`
  - `pytest 9.2.0`

## Przebieg uruchomień (100% na żywo)

1. **`uv sync`:** `Resolved 14 packages in 3ms`, `Checked 12 packages in 0.27ms` (pierwsza instalacja 12 paczek: `22ms`). Wygenerowano `uv.lock`.
2. **`uv run ruff check .`:** `All checks passed!` (pierwsza próba celowo wyłapała błąd `I001` sortowania importów w `test_kalkulator_kosztu.py`, naprawiono i zweryfikowano ponownie).
3. **`uv run mypy .` (`strict = true`):** `Success: no issues found in 2 source files`.
4. **`uv run pytest -v`:** `4 passed in 0.01s`.
5. **`uv run python kalkulator_kosztu.py`:**
   - `Koszt bez cache: $0.030000`
   - `Koszt z cache:   $0.010560`
   - `Oszczędność:     64.8%`
6. **Test mutacyjny:** zamiana `tokeny_pelne = tokeny_wejsciowe - tokeny_z_cache` na `tokeny_pelne = tokeny_wejsciowe` w `kalkulator_kosztu.py` → `FAILED test_kalkulator_kosztu.py::test_koszt_z_prompt_cache (Obtained: 0.03216, Expected: 0.01056)` → `MUTATION KILLED OK`. Mutacja cofnięta.

## Punkty odroczone do Fazy 2 (`[TODO: LIVE-API]`)

Brak — lekcja zweryfikowana w 100% na żywo.
