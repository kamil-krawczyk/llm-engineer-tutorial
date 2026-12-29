# Weryfikacja — Moduł 3, Lekcja 3 (`03-sampling-maskowanie-logitow-kwantyzacja-i-determinizm.md`)

- **Data weryfikacji:** 2026-12-29
- **Środowisko:** macOS (`darwin/arm64`, Apple M4 Pro), `nix-shell shell.nix`
- **Wersje:** `Python 3.12.16`, `uv 0.13.13`, `numpy 2.6.0`, `ruff 0.17.8`, `mypy 2.5.0`, `pytest 9.2.0`

## Przebieg uruchomień (100% na żywo)

1. **`uv sync`:** `Resolved 15 packages in 4ms`, `Installed 13 packages in 25ms`.
2. **`uv run ruff check .`:** `All checks passed!`.
3. **`uv run mypy .` (`strict = true`):** `Success: no issues found in 2 source files`.
4. **`uv run pytest -v`:** `5 passed in 0.32s` (0 warningów, z `filterwarnings = ["error::RuntimeWarning"]`).
5. **Uruchomienie `uv run python sampling_i_kwantyzacja.py`:**
   - Sampling (`T=1.0`, `min_p=0.05`): `NIP=61.8%, konta=30.7%, zamówienia=7.6%`.
   - Constrained Decoding: `"może"=0.0%, "ok"=66.8%, "error"=33.2%`.
   - Niełączność `FP16`: `(a+b)+c = 1.000000` vs `a+(b+c) = 1.000977`.
   - Kwantyzacja `70B` (H100 80 GB): `FP16` → `130.4 GiB` (`3` GPU), `FP8` → `68.5 GiB` (`2` GPU), `INT4` → `35.9 GiB` (`1` GPU).
6. **Test mutacyjny:** zamiana `logit=-math.inf` na `logit=0.0` w `maskuj_logity_dozwolone` → `1 failed, 4 passed in 0.04s` (`MUTATION KILLED OK`). Mutacja cofnięta.

## Punkty odroczone do Fazy 2

Brak — lekcja zweryfikowana w 100% na żywo.
