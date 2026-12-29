# Weryfikacja — Moduł 1, Lekcja 3 (`03-pydantic-v2-i-pytest.md`)

- **Data weryfikacji:** 2026-12-29
- **Środowisko:** macOS (`darwin/arm64`, Apple M4 Pro), `nix-shell shell.nix`
- **Wersje:** `Python 3.12.16`, `uv 0.13.13`, `pydantic 2.14.4`, `pydantic-core 2.50.5`, `ruff 0.17.8`, `mypy 2.5.0`, `pytest 9.2.0`

## Przebieg uruchomień (100% na żywo)

1. **`uv sync`:** `Resolved 18 packages in 5ms`, `Installed 16 packages in 18ms`.
2. **`uv run ruff check .`:** `All checks passed!`.
3. **`uv run mypy .` (`strict = true`):** `Success: no issues found in 2 source files`.
4. **`uv run pytest -v`:** `6 passed in 0.31s`.
5. **Test mutacyjny:** zmiana `extra="forbid"` na `extra="ignore"` w `KonfiguracjaModelu` → `FAILED test_ekstraktor_zdarzen.py::test_konfiguracja_odrzuca_nieznane_pola_i_bledna_temperature (Failed: DID NOT RAISE ValidationError)` → `MUTATION KILLED OK`. Mutacja cofnięta.

## Punkty odroczone do Fazy 2

Brak — lekcja zweryfikowana w 100% na żywo.
