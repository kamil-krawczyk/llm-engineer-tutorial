# Weryfikacja: Moduł 14, Lekcja 1 — vLLM / SGLang i load-testing

- **Data weryfikacji:** Faza 1 (lokalna, bez GPU NVIDIA).
- **Środowisko:** `nix-shell shell.nix` (Python 3.12.16, `uv 0.13.13`, `httpx 0.29.0`, `ruff 0.17.8`, `mypy 2.5.0`, `pytest 9.2.0`, `pytest-asyncio 1.5.0`).
- **Katalog projektu:** `14-serving-vllm-i-finops/code/01-vllm-load-tester/`.

## Wyniki komend Fazy 1

- `uv sync` — sukces.
- `uv run ruff check .` — `All checks passed!`.
- `uv run mypy --strict .` — `Success: no issues found in 2 source files`.
- `uv run pytest -v` — `1 passed in 0.12s` (6 równoległych zadań SSE przez `httpx.MockTransport` z `wspolbieznosc=3`).

## Test mutacyjny

- **Wstrzyknięta mutacja:** usunięcie przeliczenia sekund na milisekundy (`* 1000.0`) przy wyliczaniu `ttft_ms` w `load_tester.py`.
- **Wynik:** mutacja ZABITA (`FAILED` — `assert 0.02 >= 15.0`). Przywrócono kod i potwierdzono `1 passed`.

## Oznaczenia Fazy 2

- `[TODO: LIVE-API]` (`API-13-01` w `TODO_LIVE_API.md`): benchmark load-testera na żywo przeciwko `vLLM` na GPU (L4/A10G) dla współbieżności 1, 10 i 50.
