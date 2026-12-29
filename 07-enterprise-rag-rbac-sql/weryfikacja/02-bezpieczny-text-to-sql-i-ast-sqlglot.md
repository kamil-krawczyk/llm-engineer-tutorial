# Weryfikacja — Moduł 7, Lekcja 2 (`02-bezpieczny-text-to-sql-i-ast-sqlglot.md`)

- **Data weryfikacji:** 2026-12-29
- **Środowisko:** macOS (`darwin/arm64`, Apple M4 Pro), `nix-shell shell.nix`
- **Wersje:** `Python 3.12.16`, `sqlglot 30.41.0`, `ruff 0.17.8`, `mypy 2.5.0`, `pytest 9.2.0`

## Przebieg uruchomień (Faza 1 — 100% na żywo na `sqlglot` + SQLite `?mode=ro`)

1. **`uv sync`:** `Resolved 15 packages in 341ms`, `Installed 13 packages in 43ms`.
2. **`uv run ruff check .`:** `All checks passed!`.
3. **`uv run mypy .` (`strict = true`):** `Success: no issues found in 2 source files`.
4. **`uv run pytest -v`:** `10 passed in 0.20s` (poprawna agregacja Q3 + dopisanie `LIMIT 50`, przycięcie `LIMIT 999999` → `LIMIT 25`, zablokowanie wszystkich 8 wektorów ataków SQL).
5. **Test mutacyjny:** wyłączenie białej listy tabel (`niedozwolone = set()`) → `3 failed, 7 passed` (wyciek `pracownicy_place`, podzapytanie `IN (...)` i `sqlite_master`) → `MUTATION KILLED OK`. Mutacja cofnięta.

## Punkty odroczone do Fazy 2 (`[TODO: LIVE-API]`)

- `API-07-01` w `TODO_LIVE_API.md`: test E2E generowania SQL z pytań analitycznych po polsku na Claude/GPT/Gemini.
