# Weryfikacja: Moduł 11, Lekcja 2 — Metryki RAG, Cohen's kappa i Eval Gate w CI/CD

- **Data weryfikacji:** Faza 1 (lokalna, bez kont chmurowych).
- **Środowisko:** `nix-shell shell.nix` (Python 3.12.16, `uv 0.13.13`, `ruff 0.17.8`, `mypy`, `pytest`).
- **Katalog projektu:** `11-evals-i-obserwowalnosc/code/02-evals-i-ci-gate/`.

## Wyniki komend Fazy 1

- `uv sync` — sukces.
- `uv run ruff check .` — `All checks passed!`.
- `uv run mypy --strict .` — `Success: no issues found in 2 source files`.
- `uv run pytest -v` — `3 passed in 0.01s`:
  - `test_recall_at_k_i_mrr_licza_poprawne_wartosci` — PASSED.
  - `test_cohens_kappa_demaskuje_leniwego_sedziego_mowiacego_zawsze_true` — PASSED.
  - `test_bramka_ci_blokuje_regresje_promptu_oraz_skok_kosztu` — PASSED.

## Test mutacyjny

- **Wstrzyknięta mutacja:** zastąpienie wzoru Cohen's kappa zwykłym `accuracy` (`return round(p_o, 4)`) w `policz_cohens_kappa`.
- **Wynik:** mutacja ZABITA (`FAILED` — `assert 0.9 == 0.0 ± 1.0e-12` w `test_cohens_kappa_demaskuje_leniwego_sedziego_mowiacego_zawsze_true`). Przywrócono kod i potwierdzono `3 passed`.

## Oznaczenia Fazy 2

- `[TODO: LIVE-API]` (`API-10-01` w `TODO_LIVE_API.md`): uruchomienie live LLM-as-a-Judge na 3 dostawcach Frontier i pomiar rzeczywistego `kappa` względem etykiet człowieka.
