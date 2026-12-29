# Weryfikacja — Moduł 5, Lekcja 1 (`01-context-engineering-i-wersjonowanie-promptow.md`)

- **Data weryfikacji:** 2026-12-29
- **Środowisko:** macOS (`darwin/arm64`, Apple M4 Pro), `nix-shell shell.nix`
- **Wersje:** `Python 3.12.16`, `jinja2 3.1.6`, `pydantic 2.14.4`, `ruff 0.17.8`, `mypy 2.5.0`, `pytest 9.2.0`

## Przebieg uruchomień (100% na żywo)

1. **`uv sync`:** `Resolved 20 packages in 169ms`, `Installed 18 packages in 22ms`.
2. **`uv run ruff check .`:** `All checks passed!`.
3. **`uv run mypy .` (`strict = true`):** `Success: no issues found in 2 source files`.
4. **`uv run pytest -v`:** `3 passed in 0.33s`.
5. **Test mutacyjny:** usunięcie neutralizacji `</untrusted_document>` w `izoluj_dane_niezaufane` → `FAILED test_context_assembler.py::test_izolacja_xml_neutralizuje_probe_tag_breakout (assert 2 == 1)` → `MUTATION KILLED OK`. Mutacja cofnięta.

## Punkty odroczone do Fazy 2

Brak — lekcja zweryfikowana w 100% na żywo.
