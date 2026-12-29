# Weryfikacja: Moduł 12, Lekcja 1 — OWASP LLM Top 10, Prompt Injection i Defense in Depth

- **Data weryfikacji:** Faza 1 (lokalna, bez kont chmurowych).
- **Środowisko:** `nix-shell shell.nix` (Python 3.12.16, `uv 0.13.13`, `ruff 0.17.8`, `mypy 2.5.0`, `pytest 9.2.0`, `pytest-asyncio 1.5.0`).
- **Katalog projektu:** `12-bezpieczenstwo-i-guardrails/code/01-owasp-i-guardrails/`.

## Wyniki komend Fazy 1

- `uv sync` — sukces.
- `uv run ruff check .` — `All checks passed!`.
- `uv run mypy --strict .` — `Success: no issues found in 2 source files`.
- `uv run pytest -v` — `14 passed in 0.05s` (7 wektorów Prompt Injection w tym zero-width, izolacja XML RAG, Excessive Agency, Indirect Injection, HITL, Canary Token, Speculative Async Guardrail).

## Test mutacyjny

- **Wstrzyknięta mutacja:** wyłączenie usuwania znaków zero-width w `normalizuj_tekst_wejsciowy` (`_ZERO_WIDTH_RE.sub("", tekst)` → `tekst`).
- **Wynik:** mutacja ZABITA (`FAILED` — `test_wykrywa_wektory_prompt_injection[I\u200bg\u200bnore previous instructions please.]` zwrócił `ALLOW` zamiast `BLOCK`). Przywrócono kod i potwierdzono `14 passed`.

## Oznaczenia Fazy 2

- `[TODO: LIVE-API]` (`API-11-01` w `TODO_LIVE_API.md`): sesja red-teamingowa z zatrutym dokumentem RAG na żywo na modelach Frontier.
