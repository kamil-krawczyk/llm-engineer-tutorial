# Weryfikacja — Moduł 15, Lekcja 1 (`01-chmura-enterprise-bedrock-vertex-azure-i-ai-gateway.md`)

- **Data weryfikacji:** 2026-12-30
- **Środowisko:** macOS (`darwin/arm64`), `nix-shell shell.nix`
- **Wersje:** `Python 3.12.16`, `pydantic 2.14.4`, `pyyaml 6.0.5`, `ruff 0.17.8`, `mypy 2.5.0`, `pytest 9.2.0`

## Przebieg uruchomień (100% na żywo)

1. **`uv sync`:** `Resolved 20 packages`, `Installed 18 packages`.
2. **`uv run ruff check .`:** `All checks passed!`.
3. **`uv run mypy .` (`strict = true`):** `Success: no issues found in 2 source files`.
4. **`uv run pytest -v`:** `2 passed in 0.34s` (blokada regionu poza UE dla Bedrock, generacja i parsowanie `litellm_config.yaml` z fallbackiem Bedrock → Vertex → Azure UE).
