# Weryfikacja: Moduł 14, Lekcja 2 — Semantic Cache, Multi-Tenant Limiter i FinOps TCO

- **Data weryfikacji:** Faza 1 (lokalna, 100% na żywo).
- **Środowisko:** `nix-shell shell.nix` (Python 3.12.16, `uv 0.13.13`, `numpy 2.6.0`, `ruff 0.17.8`, `mypy 2.5.0`, `pytest 9.2.0`).
- **Katalog projektu:** `14-serving-vllm-i-finops/code/02-semantic-cache-i-finops/`.

## Wyniki komend Fazy 1

- `uv sync` — sukces.
- `uv run ruff check .` — `All checks passed!`.
- `uv run mypy --strict .` — `Success: no issues found in 2 source files`.
- `uv run pytest -v` — `3 passed in 0.44s`.

## Test mutacyjny

- **Wstrzyknięta mutacja:** usunięcie sprawdzania TTL (`if w.wygasa_o > czas` → `if True`) w `SemanticCache.szukaj`.
- **Wynik:** mutacja ZABITA (`FAILED` — `assert 'Zwrot trwa 14 dni.' is None` po upływie TTL). Przywrócono kod i potwierdzono `3 passed`.
