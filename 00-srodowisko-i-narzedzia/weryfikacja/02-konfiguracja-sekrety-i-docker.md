# Weryfikacja — Moduł 0, Lekcja 2 (`02-konfiguracja-sekrety-i-docker.md`)

- **Data weryfikacji:** 2026-12-29
- **Środowisko:** macOS (`darwin/arm64`, Apple M4 Pro), `nix-shell shell.nix`
- **Wersje narzędzi i paczek:**
  - `Python 3.12.16`
  - `uv 0.13.13 (aarch64-apple-darwin)`
  - `pydantic 2.14.4`, `pydantic-core 2.50.5`, `pydantic-settings 2.16.4`, `python-dotenv 1.2.5`
  - `ruff 0.17.8`, `mypy 2.5.0`, `pytest 9.2.0`

## Przebieg uruchomień (100% na żywo dla warstwy Python/konfiguracji)

1. **`uv sync`:** `Resolved 20 packages in 265ms`, `Installed 18 packages in 29ms`. Wygenerowano `uv.lock`.
2. **`uv run ruff check .`:** `All checks passed!`.
3. **`uv run mypy .` (`strict = true`):** `Success: no issues found in 3 source files`.
4. **`uv run pytest -v`:** `4 passed in 1.03s` (maskowanie `SecretStr`, konwersja pustych wpisów `.env` na `None` i błąd w trybie `live`, odrzucenie niepoprawnego budżetu `9999.0` / `-5.0`, pierwszeństwo zmiennej OS nad `.env`).
5. **`uv run python sprawdz_srodowisko.py`:** kod wyjścia `0`, czysty raport JSON w trybie `mock`.
6. **Test mutacyjny:** zamiana `openai_api_key: SecretStr | None = None` na `openai_api_key: str | None = None` → `FAILED test_config.py::test_secret_str_nie_wycieka_w_repr_ani_raporcie` (ujawnienie klucza w `repr`) → `MUTATION KILLED OK`. Mutacja cofnięta.

## Punkty odroczone do Fazy 2

- `[TODO: DOCKER]` (`DOCK-00` w `TODO_LIVE_API.md`): uruchomienie `docker compose up -d postgres qdrant redis && docker compose ps` (brak demona Docker na maszynie podczas Fazy 1).
