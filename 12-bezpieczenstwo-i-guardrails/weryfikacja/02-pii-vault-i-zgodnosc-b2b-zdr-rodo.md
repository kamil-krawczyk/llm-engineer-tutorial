# Weryfikacja: Moduł 12, Lekcja 2 — PII Redaction & Vault oraz ZDR, RODO i EU AI Act

- **Data weryfikacji:** Faza 1 (lokalna, bez kont chmurowych).
- **Środowisko:** `nix-shell shell.nix` (Python 3.12.16, `uv 0.13.13`, `ruff 0.17.8`, `mypy 2.5.0`, `pytest 9.2.0`).
- **Katalog projektu:** `12-bezpieczenstwo-i-guardrails/code/02-pii-vault/`.

## Wyniki komend Fazy 1

- `uv sync` — sukces.
- `uv run ruff check .` — `All checks passed!`.
- `uv run mypy --strict .` — `Success: no issues found in 2 source files`.
- `uv run pytest -v` — `8 passed in 0.01s` (łącznie z Lekcją 1: **22 automatyczne testy bezpieczeństwa i PII**).

## Test mutacyjny

- **Wstrzyknięta mutacja:** wyłączenie weryfikacji sumy kontrolnej PESEL w `PIIVault.zanonimizuj` (`if poprawny_pesel(wartosc)` → `if True`).
- **Wynik:** mutacja ZABITA (`FAILED` — `test_pii_vault_nie_maskuje_falszywych_alarmow_bez_sumy_kontrolnej` zamaskował numer zamówienia `90010112340` jako `<PII_PESEL_1>`). Przywrócono kod i potwierdzono `8 passed`.
