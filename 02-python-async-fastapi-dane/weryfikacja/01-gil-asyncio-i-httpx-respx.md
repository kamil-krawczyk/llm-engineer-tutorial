# Weryfikacja — Moduł 2, Lekcja 1 (`01-gil-asyncio-i-httpx-respx.md`)

- **Data weryfikacji:** 2026-12-29
- **Środowisko:** macOS (`darwin/arm64`, Apple M4 Pro), `nix-shell shell.nix`
- **Wersje:** `Python 3.12.16`, `uv 0.13.13`, `httpx 0.29.0`, `tenacity 9.2.1`, `respx 0.23.1`, `pytest-asyncio 1.5.0`, `ruff 0.17.8`, `mypy 2.5.0`, `pytest 9.2.0`

## Przebieg uruchomień (100% na żywo)

1. **`uv sync`:** `Resolved 23 packages in 3ms`, `Installed 21 packages in 30ms`.
2. **`uv run ruff check .`:** `All checks passed!`.
3. **`uv run mypy .` (`strict = true`):** `Success: no issues found in 2 source files`.
4. **`uv run pytest -v`:** `5 passed in 0.93s` (0 warningów po migracji `initial` → `multiplier` w `tenacity 9.2.1` i ustawieniu `asyncio_default_fixture_loop_scope = "function"`).
5. **Test mutacyjny:** dopisanie `BladTrwalyAPI` do `_czy_blad_do_ponowienia` → `FAILED test_klient_async.py::test_nie_ponawia_bledu_400 (AssertionError: assert 4 == 1)` → `MUTATION KILLED OK`. Mutacja cofnięta.

## Punkty odroczone do Fazy 2

Brak — lekcja zweryfikowana w 100% na żywo.
