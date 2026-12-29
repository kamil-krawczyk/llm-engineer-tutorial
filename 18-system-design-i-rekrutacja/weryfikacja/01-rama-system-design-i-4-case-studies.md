# Weryfikacja: Moduł 18 — LLM System Design i Rozmowy Rekrutacyjne

- **Data weryfikacji:** 100% na żywo (bez zależności od zewnętrznych kluczy API).
- **Środowisko:** `nix-shell shell.nix` (Python 3.12.16, `uv 0.13.13`, `ruff 0.17.8`, `mypy 2.5.0`, `pytest 9.2.0`).
- **Katalog projektu:** `18-system-design-i-rekrutacja/code/01-kalkulatory-system-design/`.

## Wyniki komend

- `uv sync` — sukces.
- `uv run ruff check .` — `All checks passed!`.
- `uv run mypy --strict .` — `Success: no issues found in 2 source files`.
- `uv run pytest -v` — `3 passed in 0.01s`:
  - `test_case_100k_zgloszen_obcina_koszt_o_ponad_80_procent` — PASSED (\$24 000 → \$3 360/mies., 86% oszczędności).
  - `test_pojemnosc_gpu_zawsze_uwzglednia_redundancje_n_plus_1` — PASSED (`3` karty GPU).
  - `test_budzet_latencji_voice_weryfikuje_slo_800ms` — PASSED (`740.0 ms <= 800 ms`).

## Test mutacyjny

- **Wstrzyknięta mutacja:** usunięcie redundancji `N+1` (`+ 1`) z funkcji `policz_liczbe_gpu_ha`.
- **Wynik:** mutacja ZABITA (`AssertionError: assert 2 == 3`). Przywrócono kod i potwierdzono `3 passed`.
