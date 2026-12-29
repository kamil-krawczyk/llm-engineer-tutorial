# Weryfikacja — Moduł 9, Lekcja 1 (`01-mcp-serwer-i-klient.md`)

- **Data weryfikacji:** 2026-12-30 (aktualizacja v2)
- **Środowisko:** macOS (`darwin/arm64`), `nix-shell shell.nix`
- **Wersje:** `Python 3.12.16`, `mcp 2.4.1`, `pydantic 2.14.4`, `ruff 0.17.8`, `mypy 2.5.0`, `pytest 9.2.0`, `pytest-asyncio 1.5.0`

## Przebieg uruchomień (100% na żywo — prawdziwy protokół JSON-RPC 2.0 po `stdio`)

1. **`uv sync`:** `Resolved 44 packages`, `Checked 40 packages`.
2. **`uv run ruff check .`:** `All checks passed!`.
3. **`uv run mypy .` (`strict = true`):** `Success: no issues found in 2 source files`.
4. **`uv run pytest -v`:** `2 passed in 1.39s` (`initialize`, `list_tools` + weryfikacja braku `token_autoryzacji` w `input_schema`, pinowanie SHA-256 przeciw Rug Pull, detekcja Tool Poisoning, RBAC `INC-101` / `INC-999`, `Streamable HTTP` Bearer, `read_resource`, `get_prompt`).

## Punkty odroczone do Fazy 2

Brak — pełny protokół MCP zweryfikowany w 100% na żywo.
