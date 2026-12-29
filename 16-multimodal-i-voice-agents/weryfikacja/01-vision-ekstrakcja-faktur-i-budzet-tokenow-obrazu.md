# Weryfikacja: Moduł 16, Lekcja 1 — Vision API, tokeny kafelkowania i sumy kontrolne

- **Data weryfikacji:** Faza 1 (lokalna, bez kluczy API).
- **Środowisko:** `nix-shell shell.nix` (Python 3.12.16, `uv 0.13.13`, `pydantic 2.14.4`, `ruff 0.17.8`, `mypy 2.5.0`, `pytest 9.2.0`).
- **Katalog projektu:** `16-multimodal-i-voice-agents/code/01-vision-faktury/`.

## Wyniki komend Fazy 1

- `uv sync` — sukces.
- `uv run ruff check .` — `All checks passed!`.
- `uv run mypy --strict .` — `Success: no issues found in 2 source files`.
- `uv run pytest -v` — `2 passed in 0.03s`.

## Test mutacyjny

- **Wstrzyknięta mutacja:** wyłączenie weryfikacji `suma_netto + suma_vat == suma_brutto` w `FakturaVision`.
- **Wynik:** mutacja ZABITA (`FAILED: DID NOT RAISE ValidationError`). Przywrócono kod i potwierdzono `2 passed`.

## Oznaczenia Fazy 2

- `[TODO: LIVE-API]` (`API-14-01` w `TODO_LIVE_API.md`): ekstrakcja na żywo z 2 syntetycznych faktur PNG na Vision API.
