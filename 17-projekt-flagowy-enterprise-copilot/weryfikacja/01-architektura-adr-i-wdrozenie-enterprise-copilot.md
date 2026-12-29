# Weryfikacja — Moduł 17 (`01-architektura-adr-i-wdrozenie-enterprise-copilot.md`)

- **Data weryfikacji:** 2026-12-30 (przebudowa v2)
- **Środowisko:** macOS (`darwin/arm64`), `nix-shell shell.nix`
- **Wersje:** `Python 3.12.16`, `fastapi 0.170.2`, `uvicorn 0.58.0`, `httpx 0.29.0`, `numpy 2.6.0`, `opentelemetry-sdk 1.46.2`, `pydantic 2.14.4`, `ruff 0.17.8`, `mypy 2.5.0`, `pytest 9.2.0`, `pytest-asyncio 1.5.0`

## Przebieg uruchomień (100% na żywo)

1. **`uv sync`:** `Resolved 34 packages`, `Installed 32 packages`.
2. **`uv run ruff check .`:** `All checks passed!`.
3. **`uv run mypy .` (`strict = true`):** `Success: no issues found in 4 source files` (`adapters.py`, `platform_core.py`, `app.py`, `test_platform_evals.py`).
4. **`uv run pytest -v`:** `64 passed in 0.22s`:
   - 15 wektorów Prompt Injection (`blocked` za \$0),
   - 10 testów RBAC/Multi-Tenant na hybrydowym retrieverze RRF,
   - 15 testów `PIIVaultSesji` + 7 brzegowych testów sumy kontrolnej PESEL,
   - 5 testów fallbacku Multi-Provider + 5 testów wektorowego Semantic Cache (trafienia na parafrazach + brak wycieku między rolami),
   - 7 testów integracyjnych `FastAPI`: JSON + OTel spans, typowane zdarzenia SSE/AG-UI (`run_started`, `rag_retrieved`, `text_delta`, `run_finished`), `approval_required` w SSE, trwały HITL w SQLite przeżywający restart instancji silnika, sondy K8s `/healthz`/`/readyz` + `draining` (503), rate limiting 429 oraz raport FinOps.

## Punkty odroczone do Fazy 2

- **`API-17-01` (`[TODO: LIVE-API]` + `[TODO: DOCKER]`):** podpięcie `AdapterLiveAIGateway` do działającego AI Gateway / 3 dostawców Frontier oraz zbudowanie multi-stage `Dockerfile` na lokalnym Dockerze.
