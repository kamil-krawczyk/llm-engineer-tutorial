# Weryfikacja — Moduł 4, Lekcja 2 (`02-prompt-caching-i-batch-api.md`)

- **Data weryfikacji:** 2026-12-29
- **Środowisko:** macOS (`darwin/arm64`, Apple M4 Pro), `nix-shell shell.nix`
- **Wersje:** `Python 3.12.16`, `pydantic 2.14.4`, `ruff 0.17.8`, `mypy 2.5.0`, `pytest 9.2.0`

## Przebieg uruchomień (Faza 1 — na żywo)

1. **`uv sync`:** `Resolved 18 packages in 169ms`, `Installed 16 packages in 23ms`.
2. **`uv run ruff check .`:** `All checks passed!`.
3. **`uv run mypy .` (`strict = true`):** `Success: no issues found in 2 source files`.
4. **`uv run pytest -v`:** `4 passed in 0.24s`.
5. **`uv run python caching_i_batch.py`:**
   - Koszt miesięczny bez cache: `$9,450.00`
   - Koszt miesięczny z cache: `$3,798.00`
   - Oszczędność: `$5,652.00 (59.8%)`
6. **Test mutacyjny (semantyczny):** zamiana `* cena_cache_zapis_1m` na `* cena_wejscie_1m` → `FAILED test_caching_i_batch.py::test_ekonomia_prompt_cache_uwzglednia_doplate_za_zapis_cache (assert 82.8 > 82.8)` → `MUTATION KILLED OK`. Mutacja cofnięta.

## Punkty odroczone do Fazy 2 (`[TODO: LIVE-API]`)

- `API-04-02` w `TODO_LIVE_API.md`: realny test 2 kolejnych wywołań z prefiksem > 1 500 tokenów i sprawdzenie `cache_read_input_tokens` / `cached_tokens`.
