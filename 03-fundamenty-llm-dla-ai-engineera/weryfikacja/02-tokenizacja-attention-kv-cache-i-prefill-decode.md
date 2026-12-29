# Weryfikacja — Moduł 3, Lekcja 2 (`02-tokenizacja-attention-kv-cache-i-prefill-decode.md`)

- **Data weryfikacji:** 2026-12-29
- **Środowisko:** macOS (`darwin/arm64`, Apple M4 Pro), `nix-shell shell.nix`
- **Wersje:** `Python 3.12.16`, `uv 0.13.13`, `numpy 2.6.0`, `ruff 0.17.8`, `mypy 2.5.0`, `pytest 9.2.0`

## Przebieg uruchomień (100% na żywo)

1. **`uv sync`:** `Resolved 15 packages in 3ms`, `Checked 13 packages in 0.30ms`.
2. **`uv run ruff check .`:** `All checks passed!`.
3. **`uv run mypy .` (`strict = true`):** `Success: no issues found in 2 source files`.
4. **`uv run pytest -v`:** `4 passed in 0.32s` (0 warningów, z `filterwarnings = ["error::RuntimeWarning"]`).
5. **Uruchomienie `uv run python mechanizmy_transformera.py`:**
   - `MiniBPE` (80 połączeń, korpus EN): `EN: 15 tokenów | PL: 57 tokenów | narzut PL: +280.0%`.
   - `KV Cache` (`Klasa-8B`, GQA 4:1, FP16, 1 slot): `ctx=4096 -> 512.0 MiB`, `ctx=32768 -> 4.00 GiB`, `ctx=131072 -> 16.00 GiB`.
   - `Prefill vs Decode` (`8B FP16`, prompt `8192 tok`, `900 GB/s`, `150 TFLOPS`): `TTFT=873.8 ms`, `ITL=19.0 ms/tok (52.7 tok/s)`.
6. **Test mutacyjny:** zamiana `-np.inf` na `0.0` w masce przyczynowej `self_attention_numpy` → `1 failed, 3 passed in 0.05s` (`MUTATION KILLED OK`). Mutacja cofnięta.

## Punkty odroczone do Fazy 2

Brak — lekcja zweryfikowana w 100% na żywo.
