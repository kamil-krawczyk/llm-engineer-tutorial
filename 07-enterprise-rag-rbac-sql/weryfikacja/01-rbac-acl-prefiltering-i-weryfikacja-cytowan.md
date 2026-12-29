# Weryfikacja — Moduł 7, Lekcja 1 (`01-rbac-acl-prefiltering-i-weryfikacja-cytowan.md`)

- **Data weryfikacji:** 2026-12-29
- **Środowisko:** macOS (`darwin/arm64`, Apple M4 Pro), `nix-shell shell.nix`
- **Wersje:** `Python 3.12.16`, `qdrant-client 1.21.0`, `pydantic 2.14.4`, `ruff 0.17.8`, `mypy 2.5.0`, `pytest 9.2.0`

## Przebieg uruchomień (100% na żywo)

1. **`uv sync`:** `Resolved 33 packages in 6ms`, `Installed 31 packages in 38ms`.
2. **`uv run ruff check .`:** `All checks passed!`.
3. **`uv run mypy .` (`strict = true`):** `Success: no issues found in 2 source files`.
4. **`uv run pytest -v`:** `3 passed in 1.53s` (porównanie zepsutego post-filteringu z pre-filteringiem na żywym `QdrantClient(":memory:")`, 0 wyników dla nieuprawnionego `gamma_corp`, weryfikacja cytowań `[1]` i blokada fałszywych indeksów `[2]`).
5. **Test mutacyjny:** wyłączenie `query_filter=filtr_acl` → `FAILED` w obu testach bezpieczeństwa (wyciek `beta-sekret`, `zarzad-place-1`, `zarzad-place-2`) → `MUTATION KILLED OK`. Mutacja cofnięta.

## Punkty odroczone do Fazy 2

Brak dla warstwy RBAC i weryfikacji cytowań — zweryfikowane w 100% na żywo.
