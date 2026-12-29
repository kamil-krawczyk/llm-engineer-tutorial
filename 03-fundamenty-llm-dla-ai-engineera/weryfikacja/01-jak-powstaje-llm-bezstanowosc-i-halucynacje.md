# Weryfikacja — Moduł 3, Lekcja 1 (`01-jak-powstaje-llm-bezstanowosc-i-halucynacje.md`)

- **Data weryfikacji:** 2026-12-29
- **Środowisko:** macOS (`darwin/arm64`, Apple M4 Pro), `nix-shell shell.nix`
- **Wersje:** `Python 3.12.16`, `uv 0.13.13`, `pydantic 2.14.4`, `pydantic-core 2.50.5`, `ruff 0.17.8`, `mypy 2.5.0`, `pytest 9.2.0`

## Przebieg uruchomień (100% na żywo)

1. **`uv sync`:** `Resolved 18 packages in 3ms`, `Checked 16 packages in 0.35ms`.
2. **`uv run ruff check .`:** `All checks passed!`.
3. **`uv run mypy .` (`strict = true`):** `Success: no issues found in 2 source files`.
4. **`uv run pytest -v`:** `5 passed in 0.03s`.
5. **Uruchomienie `uv run python cykl_zycia_i_koszt.py`:**
   - Pełna historia (bez cache): `138000` tok wejścia, koszt `\$0.5190`.
   - Pełna historia (cache 90%): `138000` tok (`126350` cache), koszt `\$0.1779`.
   - Okno 4 tur + cache 90%: `78000` tok (`41600` cache), koszt `\$0.2267`.
   - `MoE 30B-A3B` (FP16): VRAM wag `55.88 GiB`, odczyt/token `5.59 GiB`.
6. **Test mutacyjny:** wyłączenie `neutralizuj_znaczniki` w `renderuj_szablon_czatu` (`if False and neutralizuj_znaczniki:`) → `1 failed, 4 passed in 0.04s` (`MUTATION KILLED OK`). Mutacja cofnięta.

## Punkty odroczone do Fazy 2

Brak — lekcja zweryfikowana w 100% na żywo.
