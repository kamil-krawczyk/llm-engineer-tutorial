# Weryfikacja — Moduł 15, Lekcja 2 (`02-dockerfile-uv-healthchecks-graceful-shutdown-i-cicd.md`)

- **Data weryfikacji:** 2026-12-30
- **Środowisko:** macOS (`darwin/arm64`), `nix-shell shell.nix`
- **Wersje:** `Python 3.12.16`, `fastapi 0.170.8`, `uvicorn 0.58.0`, `pydantic 2.14.4`, `ruff 0.17.8`, `mypy 2.5.0`, `pytest 9.2.0`

## Przebieg uruchomień (100% na żywo)

1. **`uv sync`:** `Resolved 30 packages`, `Installed 28 packages`.
2. **`uv run ruff check .`:** `All checks passed!`.
3. **`uv run mypy .` (`strict = true`):** `Success: no issues found in 2 source files`.
4. **`uv run pytest -v`:** `2 passed in 0.52s` (`/healthz` vs `/readyz` przy awarii zależności, stan `draining` odrzucający nowe strumienie i zerowanie licznika aktywnych strumieni SSE).

## Punkty odroczone do Fazy 2

- `[TODO: DOCKER]`: zbudowanie i uruchomienie multi-stage `Dockerfile` na lokalnym demonie Dockera.
