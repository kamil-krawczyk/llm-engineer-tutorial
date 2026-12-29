# Weryfikacja — Moduł 1, Lekcja 1 (`01-model-pamieci-mutowalnosc-i-zasoby.md`)

- **Data weryfikacji:** 2026-12-29
- **Środowisko:** macOS (`darwin/arm64`, Apple M4 Pro), `nix-shell shell.nix`
- **Wersje:** `Python 3.12.16`, `uv 0.13.13`, `ruff 0.17.8`, `mypy 2.5.0`, `pytest 9.2.0`

## Przebieg uruchomień (100% na żywo)

1. **`uv sync`:** `Resolved 14 packages in 3ms`, `Installed 12 packages in 16ms`.
2. **`uv run ruff check .`:** `All checks passed!` (poprawiono wcześniej przekroczenie 100 znaków w linii 100).
3. **`uv run mypy .` (`strict = true`):** `Success: no issues found in 2 source files` (pierwsze uruchomienie wyłapało błąd `[exit-return]` dla `-> bool` w `__exit__`; poprawiono na `-> Literal[False]`).
4. **`uv run pytest -v`:** `4 passed in 0.01s`.
5. **Test mutacyjny:** zamiana `copy.deepcopy(historia)` na płytkie `list(historia)` → `FAILED test_sesja_czatu.py::test_brak_wycieku_miedzy_sesjami_i_brak_mutacji_wejscia (AssertionError: assert 'ZMODYFIKOWANO' == 'Cześć z firmy A')` → `MUTATION KILLED OK`. Mutacja cofnięta.

## Punkty odroczone do Fazy 2

Brak — lekcja zweryfikowana w 100% na żywo.
