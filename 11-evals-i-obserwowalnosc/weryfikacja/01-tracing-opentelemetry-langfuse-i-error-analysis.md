# Weryfikacja: Moduł 11, Lekcja 1 — Tracing OpenTelemetry, Langfuse i Error Analysis

- **Data weryfikacji:** Faza 1 (lokalna, bez kont chmurowych i Dockera).
- **Środowisko:** `nix-shell shell.nix` (Python 3.12.16, `uv 0.13.13`, `opentelemetry-api 1.46.2`, `opentelemetry-sdk 1.46.2`, `ruff 0.17.8`, `mypy`, `pytest`).
- **Katalog projektu:** `11-evals-i-obserwowalnosc/code/01-tracing-otel/`.

## Wyniki komend Fazy 1

- `uv sync` — sukces (zainstalowano `opentelemetry-api 1.46.2`, `opentelemetry-sdk 1.46.2` oraz narzędzia deweloperskie).
- `uv run ruff check .` — `All checks passed!`.
- `uv run mypy --strict .` — `Success: no issues found in 2 source files`.
- `uv run pytest -v` — `2 passed in 0.04s`:
  - `test_drzewo_spanow_otel_zachowuje_hierarchie_i_atrybuty_kosztu` — PASSED.
  - `test_taksonomia_bledow_sortuje_najczestsze_awarie` — PASSED.

## Test mutacyjny

- **Wstrzyknięta mutacja:** usunięcie linii `root_span.set_attribute("prompt.version", prompt_version)` z `tracing_llm.py`.
- **Wynik:** mutacja ZABITA (`FAILED` — `KeyError: 'prompt.version'` w `test_drzewo_spanow_otel_zachowuje_hierarchie_i_atrybuty_kosztu`). Przywrócono kod i potwierdzono `2 passed`.

## Oznaczenia Fazy 2

- `[TODO: DOCKER]` / `[TODO: LIVE-API]` (`API-10-01` w `TODO_LIVE_API.md`): uruchomienie self-hosted Langfuse (`docker compose --profile observability up -d`) i wysyłka live trace'ów przez OTLP z 3 dostawców Frontier.
