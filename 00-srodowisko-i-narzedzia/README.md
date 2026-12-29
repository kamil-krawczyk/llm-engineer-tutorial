# Moduł 0: Środowisko profesjonalnego AI Engineera

Celem tego modułu jest postawienie powtarzalnego, szybkiego i bezpiecznego warsztatu pracy w Pythonie, zanim napiszesz pierwszą linijkę kodu biznesowego. Jeśli znasz Go albo Dart, przyzwyczaiłeś się do jednego narzędzia zarządzającego pakietami, formatowaniem i typami (`go mod` / `go vet` / `gofmt` albo `dart pub` / `dart analyze` / `dart format`). W starszych projektach Pythona te zadania były rozbite między kilka powolnych i skłóconych ze sobą narzędzi. W tym module budujemy nowoczesny zestaw oparty o `uv`, `ruff`, `mypy --strict`, `pydantic-settings` oraz lokalny stos usług w `docker-compose.yml`.

## Spis lekcji

1. [Nowoczesny Python z `uv`, `ruff` i `mypy`](01-nowoczesny-python-uv-ruff-mypy.md)
2. [Konfiguracja, sekrety (`pydantic-settings`) i infrastruktura lokalna (`docker-compose`)](02-konfiguracja-sekrety-i-docker.md)

## Tabela pokrycia planu

| Punkt planu (`PLAN_TUTORIALI_LLM_ENGINEER.md`) | Lekcja i sekcja |
| :--- | :--- |
| 0.1 Nowoczesny Python z `uv`: `pyproject.toml`, `uv.lock`, `.venv`, `uv run` | [Lekcja 1 — sekcje 1, 2 i 4](01-nowoczesny-python-uv-ruff-mypy.md#1-dlaczego-uv-zastąpił-pip-venv-i-poetry) |
| 0.2 Jakość kodu jak w Go/Dart: `ruff`, `mypy`, komendy weryfikacji | [Lekcja 1 — sekcje 3 i 4](01-nowoczesny-python-uv-ruff-mypy.md#3-statyczna-jakość-kodu-ruff-i-mypy-w-trybie-strict) |
| 0.3 Konfiguracja i sekrety: `pydantic-settings`, `.env` / `.env.example`, limity budżetu | [Lekcja 2 — sekcje 1, 2 i 3](02-konfiguracja-sekrety-i-docker.md#2-typowana-konfiguracja-w-pydantic-settings-i-ochrona-przez-secretstr) |
| 0.3 Infrastruktura lokalna: `docker-compose.yml` (Postgres `pgvector`, Qdrant, Redis, Langfuse) | [Lekcja 2 — sekcja 4](02-konfiguracja-sekrety-i-docker.md#4-lokalna-infrastruktura-ai-w-docker-composeyml) |

## Weryfikacja modułu

Wszystkie przykłady i testy z tego modułu uruchamiasz w jednym środowisku Nix z katalogu głównego kursu:

```bash
cd llm-engineer-tutorial
nix-shell shell.nix --run '
  (cd 00-srodowisko-i-narzedzia/code/01-warsztat-jakosci && uv sync && uv run ruff check . && uv run mypy . && uv run pytest -v) &&
  (cd 00-srodowisko-i-narzedzia/code/02-konfiguracja-sekrety && uv sync && uv run ruff check . && uv run mypy . && uv run pytest -v)
'
```

Dzienniki rzeczywistych uruchomień znajdują się w katalogu `weryfikacja/`:
- [weryfikacja/01-nowoczesny-python-uv-ruff-mypy.md](weryfikacja/01-nowoczesny-python-uv-ruff-mypy.md)
- [weryfikacja/02-konfiguracja-sekrety-i-docker.md](weryfikacja/02-konfiguracja-sekrety-i-docker.md)

---

[Powrót do spisu treści](../README.md) | [Słownik pojęć](../SLOWNIK_LLM_ENG.md)
