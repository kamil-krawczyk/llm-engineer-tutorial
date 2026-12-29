# Weryfikacja: Moduł 13, Lekcja 2 — SFT / LoRA, DPO / GRPO oraz OpenAI API i Modal

- **Data weryfikacji:** Faza 1 (lokalna, bez kont chmurowych).
- **Środowisko:** `nix-shell shell.nix` (Python 3.12.16, `uv 0.13.13`, `pydantic 2.14.4`, `ruff 0.17.8`, `mypy 2.5.0`, `pytest 9.2.0`).
- **Katalog projektu:** `13-finetuning-destylacja-chmura/code/02-sft-dpo-walidator/`.

## Wyniki komend Fazy 1

- `uv sync` — sukces.
- `uv run ruff check .` — `All checks passed!`.
- `uv run mypy --strict .` — `Success: no issues found in 2 source files`.
- `uv run pytest -v` — `2 passed in 0.23s`.

## Test mutacyjny

- **Wstrzyknięta mutacja:** wyłączenie walidacji `chosen != rejected` w `ParaDPO.sprawdz_roznice_par` (`self.chosen.strip() == self.rejected.strip()` → `False`).
- **Wynik:** mutacja ZABITA (`FAILED` — `assert 2 == 1` w `test_walidator_dpo_blokuje_identyczne_chosen_i_rejected`). Przywrócono kod i potwierdzono `2 passed`.

## Oznaczenia Fazy 2

- `[TODO: LIVE-API]` (`API-12-01` w `TODO_LIVE_API.md`): uruchomienie 1 krótkiego treningu SFT (OpenAI Fine-Tuning API) lub LoRA (Modal GPU) i porównanie wyników przed vs po na Golden Dataset.
