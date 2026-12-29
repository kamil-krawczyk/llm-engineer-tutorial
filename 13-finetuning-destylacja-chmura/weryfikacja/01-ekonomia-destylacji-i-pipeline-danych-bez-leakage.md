# Weryfikacja: Moduł 13, Lekcja 1 — Ekonomia destylacji i pipeline danych bez data leakage

- **Data weryfikacji:** Faza 1 (lokalna, bez kont chmurowych).
- **Środowisko:** `nix-shell shell.nix` (Python 3.12.16, `uv 0.13.13`, `ruff 0.17.8`, `mypy 2.5.0`, `pytest 9.2.0`).
- **Katalog projektu:** `13-finetuning-destylacja-chmura/code/01-destylacja-i-dataset/`.

## Wyniki komend Fazy 1

- `uv sync` — sukces.
- `uv run ruff check .` — `All checks passed!`.
- `uv run mypy --strict .` — `Success: no issues found in 2 source files`.
- `uv run pytest -v` — `3 passed in 0.01s`:
  - `test_ekonomia_destylacji_pokazuje_ponad_10x_redukcje_i_szybki_zwrot` — PASSED.
  - `test_filtracja_i_deduplikacja_odrzuca_zly_json_i_duplikaty_z_innym_case` — PASSED.
  - `test_wykrywanie_data_leakage_lapie_duplikaty_i_bliskie_parafrazy` — PASSED (Jaccard = `0.8`).

## Test mutacyjny

- **Wstrzyknięta mutacja:** wyłączenie normalizacji tekstu przed hashowaniem w `filtruj_i_deduplikuj` (`normalizuj_tekst(p.prompt)` → `p.prompt`).
- **Wynik:** mutacja ZABITA (`FAILED` — `assert 2 == 1` w `test_filtracja_i_deduplikacja_odrzuca_zly_json_i_duplikaty_z_innym_case`). Przywrócono kod i potwierdzono `3 passed`.
