---
id: llm-eng-00-02
title: Konfiguracja, sekrety i infrastruktura lokalna
difficulty: Podstawowy
section: Część I — Wbudowany kurs: Produkcyjny Python dla AI / LLM Engineera
prerequisites:
  - 01-nowoczesny-python-uv-ruff-mypy.md
---

# 2. Konfiguracja, sekrety (`pydantic-settings`) i infrastruktura lokalna (`docker-compose`)

## Informacje o module

- **Poziom trudności:** Podstawowy.
- **Wymagania wstępne:** [Lekcja 1: Nowoczesny Python z `uv`, `ruff` i `mypy`](01-nowoczesny-python-uv-ruff-mypy.md). Nie musisz mieć jeszcze kont ani płatnych kluczy API u OpenAI, Anthropic czy Google ani uruchomionego Dockera — cały kod konfiguracyjny i testy bezpieczeństwa wykonasz w 100% lokalnie.
- **Cele nauki:** Po tej lekcji potrafisz:
  1. Wyjaśnić realny wektor wycieku kluczy API (repozytoria, logi, tracebacki) oraz policzyć finansowe konsekwencje braku limitów budżetu na kontach LLM.
  2. Zbudować typowaną warstwę konfiguracji w `pydantic-settings` z kolejnością priorytetów (`env` OS > `.env` > wartości domyślne), ochroną sekretów przez `SecretStr` i twardą walidacją bezpieczników FinOps.
  3. Udowodnić w teście mutacyjnym, że zamiana `SecretStr` na zwykły `str` powoduje jawny wyciek klucza do reprezentacji obiektu i logów.
  4. Zrozumieć rolę czterech usług z `docker-compose.yml` (PostgreSQL z `pgvector`, Qdrant, Redis, opcjonalny profil Langfuse), ich koszt pamięciowy oraz momenty, w których kontenery warto zastąpić lekkimi zamiennikami w pamięci.

---

W klasycznym backendzie webowym najgorszy skutek pomyłki w konfiguracji to zwykle awaria usługi (HTTP 500) albo nieudane połączenie z bazą danych. W inżynierii LLM do klasycznych awarii dochodzi drugi, wyjątkowo bolesny wymiar: **bezpośredni, nieograniczony drenaż karty kredytowej**. Publiczne repozytoria na GitHubie są skanowane w czasie rzeczywistym przez zautomatyzowane boty wyszukujące prefiksy `sk-proj-...`, `sk-ant-...` czy `AIza...`. Od przypadkowego `git push` z plikiem `.env` do wyczerpania całego limitu na koncie OpenAI lub Anthropic mija często mniej niż 60 sekund.

Nawet jeśli nigdy nie wyślesz klucza do Gita, równie groźne są dwa inne błędy: wypisanie obiektu konfiguracji do logów lub systemu śledzenia błędów (Sentry / Datadog / Langfuse), gdzie zwykły `str` ląduje otwartym tekstem, oraz uruchomienie pętli agentowej bez twardego limitu wydatków. W tej lekcji zbudujemy odporną warstwę konfiguracji w `pydantic-settings`, pokażemy na liczbach, ile kosztuje jedna nieskończona pętla bez bezpiecznika, a następnie przeanalizujemy nasz lokalny stos infrastruktury w `docker-compose.yml`.

## 1. Ekonomia błędu: ile kosztuje brak bezpieczników na kontach LLM

Zanim napiszesz pierwszą linię konfiguracji, policzmy konkretny scenariusz awarii, który regularnie zdarza się początkującym zespołom AI. Załóżmy, że testujesz agenta z pętlą `while`, który przy każdym błędzie narzędzia ponawia próbę, dopisując błąd do historii rozmowy. Model frontier kosztuje \$3 / 1M tokenów wejściowych i \$15 / 1M wyjściowych. Średnie zapytanie w rozrastającej się pętli ma 20 000 tokenów wejścia i 1 000 tokenów wyjścia, czyli pojedyncze wywołanie kosztuje:

$$\frac{20\thinspace 000}{10^6} \times 3 + \frac{1\thinspace 000}{10^6} \times 15 = 0{,}06 + 0{,}015 = 0{,}075\text{ USD}$$

Jeśli skrypt wykonuje 5 równoległych zadań po 1 wywołaniu co 3 sekundy (100 zapytań na minutę), w ciągu jednej godziny spala $100 \times 60 \times 0{,}075 = 450\text{ USD}$. Zostawienie takiego procesu na noc (8 godzin) bez limitu kroków w kodzie i bez twardego limitu miesięcznego (*hard spend limit*) w panelu dostawcy oznacza rachunek na **\$3 600** z jednego błędu `if` w warunku stopu.

Dlatego w produkcyjnej inżynierii LLM stosuje się **obronę w głąb** (*defense in depth*) na trzech niezależnych poziomach:
1. **Poziom konta dostawcy (przed Fazą 2):** w panelu billingowym każdego dostawcy (OpenAI, Anthropic, Google Cloud) ustawiasz twardy miesięczny limit wydatków (*hard cap*, na potrzeby nauki \$15–\$30) i wyłączasz automatyczne doładowywanie karty (*auto-recharge*).
2. **Poziom repozytorium i systemu plików:** plik `.env` oraz wszystkie jego warianty (`.env.local`, `.env.prod`) są na stałe wpisane do `.gitignore`, a do Gita trafia wyłącznie szablon `.env.example` z pustymi wartościami.
3. **Poziom kodu aplikacji:** aplikacja nigdy nie sięga bezpośrednio po rozsiane po plikach `os.getenv("OPENAI_API_KEY")` bez walidacji. Ładuje całą konfigurację raz, na starcie, przez ścisły schemat `pydantic-settings` z typem `SecretStr` i twardymi ograniczeniami na budżet, timeout i współbieżność.

## 2. Typowana konfiguracja w `pydantic-settings` i ochrona przez `SecretStr`

Dlaczego samo `os.getenv("LLM_MONTHLY_BUDGET_USD", "20.0")` jest złym pomysłem w produkcyjnym Pythonie? Po pierwsze, `os.getenv` zawsze zwraca `str | None`. Jeśli ktoś wpisze w zmiennej środowiskowej literówkę `"dwadzieścia"` albo zostawi pusty wpis `OPENAI_API_KEY=` (jak w pliku `.env.example` skopiowanym bez uzupełnienia), `os.getenv` nie zaprotestuje przy starcie serwisu — aplikacja wstanie pozornie zdrowa i wysypie się dopiero pół godziny później na pierwszym żądaniu użytkownika, rzucając `ValueError` albo `401 Unauthorized` z odległego API. Po drugie, klucze trzymane jako zwykły `str` w `dataclass` lub słowniku wyciekają przy każdym `repr(settings)`, `logger.info("Start: %s", settings)` czy automatycznym zrzucie zmiennych lokalnych w tracebacku.

Biblioteka **`pydantic-settings`** (zbudowana na silniku `Pydantic v2`, który szczegółowo rozbierzemy w Module 1) rozwiązuje oba problemy przy starcie procesu (*fail fast*). Gdy tworzysz instancję klasy dziedziczącej po `BaseSettings`, biblioteka wykonuje deterministyczny łańcuch ładowania źródeł w ścisłej kolejności priorytetów (od najwyższego do najniższego):

```mermaid
flowchart LR
    A["1. Argumenty konstruktora AppSettings(...)"] --> B["2. Zmienne środowiskowe systemu OS"]
    B --> C["4. Plik .env"]
    C --> D["5. Wartości domyślne w klasie"]
    D --> E["Walidacja typów i zakresów w pydantic-core"]
```

Ta kolejność jest krytyczna dla wdrożeń i testów: na laptopie wygodnie trzymasz klucze w lokalnym `.env`, ale na produkcji w Kubernetesie lub w testach `pytest` (`monkeypatch.setenv`) zmienna środowiskowa procesu **zawsze wygrywa** z plikiem `.env` na dysku.

Drugim kluczowym elementem jest typ **`SecretStr`**. Pod spodem `SecretStr` jest lekkim obiektem opakowującym napis, który nadpisuje metody `__repr__` i `__str__` tak, by zawsze zwracały zamaskowany ciąg `'**********'` zamiast właściwej wartości. Również domyślna serializacja do słownika lub JSON-a ukrywa sekret. Aby odczytać prawdziwy klucz dokładnie w jednym miejscu — przy inicjalizacji klienta SDK (`AsyncOpenAI(api_key=...)`) — musisz jawnie wywołać metodę `.get_secret_value()`. Dzięki temu przypadkowe zalogowanie obiektu konfiguracji nie zapisze klucza na dysku ani w systemie monitoringu.

Przyjrzyjmy się naszej konfiguracji `AppSettings` z katalogu `code/02-konfiguracja-sekrety/`. Zwróć uwagę na trzy detale produkcyjne:
- walidator `puste_na_none` z `mode="before"` zamienia pusty napis z `.env` (`OPENAI_API_KEY=`) na `None`, zanim `Pydantic` owinie go w `SecretStr` (bez tego pusty wpis wyglądałby jak „ustawiony” klucz o długości 0!),
- pola bezpieczników FinOps używają ograniczeń `Field(gt=0.0, le=500.0)` — przypadkowe wpisanie `9999` albo `-5` natychmiast przerywa start aplikacji błędem `ValidationError`,
- pole `llm_mode: Literal["mock", "local", "live"] = "mock"` jawnie oddziela Fazę 1 (bez kluczy chmurowych) od Fazy 2 (`live`, w której metoda `sprawdz_gotowosc_live()` wymaga co najmniej jednego niepustego klucza Frontier API).

```toml
# plik: 02-konfiguracja-sekrety/pyproject.toml
[project]
name = "m00-konfiguracja-sekrety"
version = "0.1.0"
description = "Moduł 0, Lekcja 2: bezpieczna konfiguracja przez pydantic-settings i SecretStr."
requires-python = ">=3.12"
dependencies = [
    "pydantic-settings>=2.7.0",
]

[dependency-groups]
dev = [
    "mypy>=1.14.0",
    "pytest>=8.3.0",
    "ruff>=0.9.0",
]

[tool.ruff]
target-version = "py312"
line-length = 100

[tool.ruff.lint]
select = ["E", "F", "I", "UP", "B", "SIM"]

[tool.mypy]
python_version = "3.12"
strict = true
warn_unreachable = true

[tool.pytest.ini_options]
testpaths = ["."]
```

```python
# plik: 02-konfiguracja-sekrety/config.py
"""Typowana konfiguracja aplikacji LLM z ochroną sekretów (SecretStr)."""

from __future__ import annotations

from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class AppSettings(BaseSettings):
    """Centralna konfiguracja ładowana ze zmiennych środowiskowych i pliku .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Klucze API jako SecretStr — nigdy nie wypisywane jawnie w repr()/logach
    openai_api_key: SecretStr | None = None
    anthropic_api_key: SecretStr | None = None
    gemini_api_key: SecretStr | None = None

    # Lokalny fallback (OpenAI-compatible)
    local_openai_base_url: str = "http://127.0.0.1:8080/v1"

    # Twarde bezpieczniki FinOps i sieci
    llm_monthly_budget_usd: float = Field(default=20.0, gt=0.0, le=500.0)
    llm_request_timeout_seconds: float = Field(default=30.0, gt=1.0, le=300.0)
    llm_max_concurrent_requests: int = Field(default=5, ge=1, le=50)

    # Tryb uruchomienia: mock/local nie wymaga płatnych kluczy chmurowych
    llm_mode: Literal["mock", "local", "live"] = "mock"

    @field_validator("openai_api_key", "anthropic_api_key", "gemini_api_key", mode="before")
    @classmethod
    def puste_na_none(cls, wartosc: object) -> object:
        """Traktuje pusty string z `.env` (np. `OPENAI_API_KEY=`) jako brak klucza."""
        if isinstance(wartosc, str) and wartosc.strip() == "":
            return None
        return wartosc

    def aktywni_dostawcy(self) -> list[str]:
        """Zwraca listę dostawców, dla których skonfigurowano niepusty klucz API."""
        mapa = {
            "openai": self.openai_api_key,
            "anthropic": self.anthropic_api_key,
            "gemini": self.gemini_api_key,
        }
        return [nazwa for nazwa, sekret in mapa.items() if sekret is not None]

    def sprawdz_gotowosc_live(self) -> None:
        """W trybie `live` wymusza obecność co najmniej jednego klucza Frontier API."""
        if self.llm_mode == "live" and not self.aktywni_dostawcy():
            raise RuntimeError(
                "Tryb LLM_MODE=live wymaga ustawienia co najmniej jednego klucza: "
                "OPENAI_API_KEY, ANTHROPIC_API_KEY lub GEMINI_API_KEY."
            )

    def bezpieczny_raport(self) -> dict[str, object]:
        """Zwraca raport diagnostyczny bezpieczny do zapisu w logach (zero sekretów)."""
        return {
            "llm_mode": self.llm_mode,
            "aktywni_dostawcy": self.aktywni_dostawcy(),
            "budzet_miesieczny_usd": self.llm_monthly_budget_usd,
            "timeout_s": self.llm_request_timeout_seconds,
            "max_rownolegle": self.llm_max_concurrent_requests,
            "openai_ustawiony": self.openai_api_key is not None,
            "anthropic_ustawiony": self.anthropic_api_key is not None,
            "gemini_ustawiony": self.gemini_api_key is not None,
        }
```

Obok klasy konfiguracji trzymamy prosty skrypt diagnostyczny `sprawdz_srodowisko.py`, który potrafi w jednym poleceniu wypisać stan aplikacji jako poprawny JSON gotowy do logów startowych kontenera, bez ujawnienia nawet jednego znaku klucza API.

```python
# plik: 02-konfiguracja-sekrety/sprawdz_srodowisko.py
"""Skrypt diagnostyczny weryfikujący konfigurację bez ujawniania kluczy."""

from __future__ import annotations

import json
import sys

from config import AppSettings


def main() -> int:
    ustawienia = AppSettings()
    try:
        ustawienia.sprawdz_gotowosc_live()
    except RuntimeError as err:
        print(f"BŁĄD KONFIGURACJI: {err}", file=sys.stderr)
        return 1

    print(json.dumps(ustawienia.bezpieczny_raport(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

Kiedy **nie** używać `.env`? W produkcji (AWS, GCP, Kubernetes) nigdy nie umieszczaj pliku `.env` w obrazie Dockera ani nie kopiuj go ręcznie przez `scp` na serwer. Tam zmienne środowiskowe wstrzykuje menedżer sekretów (np. AWS Secrets Manager, GCP Secret Manager, Vault lub Kubernetes Secrets), a `pydantic-settings` dzięki swojej hierarchii priorytetów bez żadnej zmiany w kodzie wczyta je prosto ze środowiska procesu. Zwróć też uwagę na ustawienie `extra="ignore"` w `SettingsConfigDict`: pozwala ono trzymać w jednym pliku `.env` zmienne dla kilku usług (np. `DATABASE_URL` dla Postgresa i `OPENAI_API_KEY` dla aplikacji) bez wywalania błędu o nieznanych kluczach; gdybyś chciał maksymalnie rygorystycznego wykrywania literówek w nazwach zmiennych, w dedykowanym serwisie ustawiasz `extra="forbid"` i prefiks np. `env_prefix="APP_"`.

## 3. Weryfikacja ochrony sekretów i test mutacyjny

Zanim uwierzymy, że `SecretStr` i walidatory naprawdę działają, napiszmy testy weryfikujące cztery krytyczne niezmienniki: brak wycieku sekretu w `repr()` i raporcie, poprawne traktowanie pustych linii w `.env`, odrzucenie niebezpiecznego budżetu oraz pierwszeństwo zmiennej systemowej nad plikiem `.env`.

```python
# plik: 02-konfiguracja-sekrety/test_config.py
"""Testy bezpieczeństwa konfiguracji, maskowania sekretów i bezpieczników budżetu."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from config import AppSettings


def test_secret_str_nie_wycieka_w_repr_ani_raporcie(monkeypatch: pytest.MonkeyPatch) -> None:
    tajny_klucz = "sk-test-sekretny-klucz-1234567890"
    monkeypatch.setenv("OPENAI_API_KEY", tajny_klucz)
    monkeypatch.setenv("LLM_MODE", "live")

    ustawienia = AppSettings(_env_file=None)  # type: ignore[call-arg]
    tekst_repr = repr(ustawienia)
    raport_str = str(ustawienia.bezpieczny_raport())

    assert tajny_klucz not in tekst_repr
    assert tajny_klucz not in raport_str
    assert "**********" in tekst_repr
    assert ustawienia.aktywni_dostawcy() == ["openai"]
    assert ustawienia.openai_api_key is not None
    assert ustawienia.openai_api_key.get_secret_value() == tajny_klucz


def test_puste_klucze_z_env_sa_traktowane_jako_brak(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    env_file = tmp_path / ".env"
    env_file.write_text(
        "OPENAI_API_KEY=\nANTHROPIC_API_KEY=   \nLLM_MODE=live\n",
        encoding="utf-8",
    )

    ustawienia = AppSettings(_env_file=env_file)  # type: ignore[call-arg]
    assert ustawienia.aktywni_dostawcy() == []
    with pytest.raises(RuntimeError, match="Tryb LLM_MODE=live wymaga"):
        ustawienia.sprawdz_gotowosc_live()


def test_odrzuca_niebezpieczny_budzet(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_MONTHLY_BUDGET_USD", "9999.0")
    with pytest.raises(ValidationError):
        AppSettings(_env_file=None)  # type: ignore[call-arg]

    monkeypatch.setenv("LLM_MONTHLY_BUDGET_USD", "-5.0")
    with pytest.raises(ValidationError):
        AppSettings(_env_file=None)  # type: ignore[call-arg]


def test_zmienna_os_nadpisuje_plik_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("LLM_MONTHLY_BUDGET_USD=15.0\n", encoding="utf-8")
    monkeypatch.setenv("LLM_MONTHLY_BUDGET_USD", "42.0")

    ustawienia = AppSettings(_env_file=env_file)  # type: ignore[call-arg]
    assert ustawienia.llm_monthly_budget_usd == pytest.approx(42.0)
```

W katalogu `00-srodowisko-i-narzedzia/code/02-konfiguracja-sekrety` uruchamiamy cały łańcuch:

```bash
cd 00-srodowisko-i-narzedzia/code/02-konfiguracja-sekrety
uv sync
uv run ruff check .
uv run mypy .
uv run pytest -v
uv run python sprawdz_srodowisko.py
```

Wszystkie 4 testy przechodzą (`4 passed in 1.03s`), `ruff` i `mypy --strict` zgłaszają zero błędów, a `sprawdz_srodowisko.py` wypisuje czysty raport JSON w trybie `mock`:

```json
{
  "llm_mode": "mock",
  "aktywni_dostawcy": [],
  "budzet_miesieczny_usd": 20.0,
  "timeout_s": 30.0,
  "max_rownolegle": 5,
  "openai_ustawiony": false,
  "anthropic_ustawiony": false,
  "gemini_ustawiony": false
}
```

A teraz **zepsujmy celowo zabezpieczenie** (test mutacyjny): w `config.py` zmieniliśmy pole `openai_api_key: SecretStr | None = None` na zwykłe `openai_api_key: str | None = None`. Natychmiast po uruchomieniu `uv run pytest -q` test wyleciał i pokazał dokładnie to, co wydarzyłoby się w produkcyjnych logach:

```text
FAILED test_config.py::test_secret_str_nie_wycieka_w_repr_ani_raporcie
E       assert 'sk-test-sek...z-1234567890' not in "AppSettings...mode='live')"
E         'sk-test-sekretny-klucz-1234567890' is contained here:
E           AppSettings(openai_api_key='sk-test-sekretny-klucz-1234567890', ...)
```

Jedna zmiana typu z `SecretStr` na `str` natychmiast odsłoniła cały klucz w `repr(ustawienia)`. Po cofnięciu mutacji wszystkie testy ponownie przeszły na zielono.

## 4. Lokalna infrastruktura AI w `docker-compose.yml`

Nowoczesny system LLM w produkcji to nie sam skrypt odpytujący API, lecz zestaw współpracujących usług stanowych. W katalogu głównym kursu przygotowaliśmy plik `../docker-compose.yml` obejmujący cztery usługi, z których będziemy korzystać w dalszych modułach:

1. **PostgreSQL 16 + `pgvector` (port 5432, ok. 150–300 MB RAM na starcie):** relacyjna baza danych przechowująca jednocześnie dokumenty, uprawnienia użytkowników (RBAC/ACL), indeks pełnotekstowy (`tsvector`/GIN), wektory embeddingów (`vector` + HNSW) oraz checkpointy grafów `LangGraph`. Jej największa zaleta produkcyjna to **transakcyjna spójność ACID**: usunięcie dokumentu lub odebranie użytkownikowi dostępu w jednej transakcji SQL natychmiast ukrywa też jego wektory.
2. **Qdrant (porty 6333 HTTP / 6334 gRPC, ok. 150–400 MB RAM):** wyspecjalizowana baza wektorowa napisana w Rust, z natywnym filtrowaniem metadanych (*payload indexes*) w trakcie przechodzenia grafu HNSW i wbudowaną obsługą wektorów rzadkich (*sparse vectors* pod BM25/SPLADE). Poznasz ją w Modułach 6–7 jako alternatywę dla `pgvector` przy dziesiątkach milionów wektorów.
3. **Redis 7.4 (port 6379, ok. 30–100 MB RAM):** szybki magazyn w pamięci z trwałością AOF, używany w Modułach 14 i 15 jako **Semantic Cache** (buforowanie odpowiedzi dla semantycznie podobnych zapytań w ~1–3 ms za \$0) oraz licznik limitów tokenowych na najemcę (*multi-tenant rate limiting*).
4. **Langfuse + dedykowana baza Postgres (port 3000, profil `observability`, ok. 600–900 MB RAM):** platforma obserwowalności dla LLM (drzewa trace'ów, koszty, prompt registry, wyniki ewaluacji). Celowo umieściliśmy ją w profilu `profiles: ["observability"]`, dzięki czemu domyślne `docker compose up -d` uruchamia wyłącznie lekkie trio Postgres + Qdrant + Redis (łączny ślad pamięciowy ok. **0,4–0,8 GB RAM**), a pełne UI Langfuse dołączasz dopiero od Modułu 11 flagą `--profile observability` (razem ok. **1,2–1,7 GB RAM**).

Zwróć uwagę na **healthchecki** w `docker-compose.yml` (`pg_isready`, `/readyz`, `redis-cli ping`). Samo wystartowanie kontenera Docker nie oznacza, że Postgres przyjmuje już połączenia TCP — bez `condition: service_healthy` serwisy zależne (jak `langfuse-web`) wywalają się w pętli restartów przez pierwsze 3–5 sekund.

Kiedy **nie** uruchamiać Dockera? Podczas szybkich testów jednostkowych i w pętli red–green–refactor. Stawianie czterech kontenerów tylko po to, żeby sprawdzić logikę chunkera, kalkulatora kosztów albo walidatora AST SQL, wydłuża czas pętli zwrotnej z 50 ms do kilkunastu sekund. Dlatego w naszym kursie projektujemy dostęp do baz i cache przez interfejsy `Protocol`: w testach jednostkowych i Fazie 1 działają deterministyczne odpowiedniki w pamięci (SQLite FTS5, Qdrant `:memory:`, lekki backend cache), a pełne kontenery Dockerowe wpinamy w testach integracyjnych.

> [!NOTE] [TODO: DOCKER]
> Na maszynie użytej do weryfikacji Fazy 1 nie zainstalowano demona Docker (`docker not found`). Sam plik `docker-compose.yml` jest gotowy w katalogu głównym kursu, a pozycja `DOCK-00` została dopisana do [TODO_LIVE_API.md](../TODO_LIVE_API.md). Gdy uruchomisz Docker Engine / OrbStack / Colima w Fazie 2, zweryfikuj stos poleceniem:
> ```bash
> cd llm-engineer-tutorial
> docker compose up -d postgres qdrant redis && docker compose ps
> ```

## 5. Mapa narzędzi całego kursu — z czego będziesz korzystać i do czego to służy

W trakcie kursu poznasz pełny, aktualny stos technologiczny inżyniera **Applied AI / LLM Engineer**. Aby żadna nazwa narzędzia nie była dla Ciebie czarną skrzynką, poniżej znajdziesz przejrzystą mapę całego ekosystemu (każde z nich dokładnie rozbieramy w dedykowanym module):

| Kategoria | Narzędzie / platforma | Czym jest i do czego służy | Moduł |
| :--- | :--- | :--- | :---: |
| **Warsztat Pythona** | **`uv`**, **`ruff`**, **`mypy`**, **`pytest`** | Błyskawiczny menedżer `.venv`/`uv.lock` (Rust), linter/formatter (Rust), statyczny checker typów (`--strict`) oraz framework testów. | 00–01 |
| **Kontrakty i HTTP** | **`Pydantic v2`**, **`FastAPI`**, **`httpx`**, **`respx`** | Walidacja danych i schematy JSON Schema (Rdzeń w Rust), asynchroniczny framework API/SSE/WebSocket, klient HTTP `asyncio` i deterministyczny mock sieci. | 01–02 |
| **Modele chmurowe** | **OpenAI / Anthropic / Google GenAI SDK** | Oficjalne biblioteki do wywoływania modeli Frontier (Responses API, Messages API, Gemini), streamingu, Prompt Cachingu i Batch API. | 04–05 |
| **Chmury Enterprise i brama** | **AWS Bedrock**, **GCP Vertex AI**, **Azure AI Foundry**, **`LiteLLM Proxy`** | Hostowane modele Frontier w regionach UE z uwierzytelnianiem IAM/OIDC oraz centralny **AI Gateway** zarządzający budżetami zespołów i fallbackiem. | 15 |
| **RAG i dane** | **`Docling`**, **`PostgreSQL + pgvector`**, **`Qdrant`**, **`sqlglot`** | Parser złożonych PDF-ów/tabel do Markdowna, relacyjna baza z wektorami i ACID RBAC, dedykowana baza wektorowa w Rust oraz parser AST SQL chroniący przed wstrzyknięciem SQL. | 06–07 |
| **Agenci i protokoły** | **`MCP`**, **`PydanticAI`**, **`LangGraph`**, **A2A**, **`Temporal`** | Standard podpinania narzędzi (JSON-RPC 2.0), typowany framework agentów, stanowy silnik grafów z checkpointingiem/HITL, protokół agent↔agent oraz *Durable Execution* odporny na restarty. | 08–10 |
| **Obserwowalność i Evals** | **`OpenTelemetry`**, **`Langfuse`**, **`pydantic-evals`** | Standard śledzenia rozproszonego (*traces/spans*), platforma analizy kosztów/promptów i eksperymentów oraz zautomatyzowane bramki jakości w CI/CD. | 11 |
| **Open-weight i GPU** | **Hugging Face Hub**, **`vLLM`**, **`SGLang`**, **Modal / RunPod** | Rejestr modeli i zbiorów danych („GitHub dla AI”), serwerowe silniki inferencji GPU (*PagedAttention* + *Continuous Batching*) oraz wynajem serwerowych GPU na żądanie do fine-tuningu i benchmarków. | 13–14 |
| **Cache i FinOps** | **`Redis` / Redis Stack** | Ultraszybki magazyn w pamięci pod **Semantic Cache** (odpowiedzi za \$0 dla parafraz) i wielonajemcowe limity tokenów (*rate limiting*). | 14, 17 |
| **Voice i przeglądarka** | **WebRTC (`LiveKit` / `Pipecat`)**, **`Playwright MCP`** | Transport niskolatencyjny UDP z tłumieniem echa dla agentów głosowych (< 800 ms) oraz sterowanie przeglądarką przez Accessibility Tree (Browser Use). | 16 |

> **Ważna uwaga dla początkujących o „OpenAI-compatible API”:** w kolejnych modułach (szczególnie przy `LiteLLM Proxy`, `vLLM` i `SGLang`) zobaczysz, że klienci rozmawiają z lokalnym serwerem albo bramą chmurową używając formatu `/v1/chat/completions` (a czasem wręcz biblioteki `openai` z podmienionym `base_url`). To **nie** znaczy, że dane trafiają do firmy OpenAI — format `/v1/chat/completions` stał się po prostu wspólnym standardem protokołu HTTP/JSON całego ekosystemu AI.

### Najczęstsze problemy na starcie (*Troubleshooting*)

1. **Błąd `401 Unauthorized` albo `insufficient_quota` w Fazie 2 (Live API):** bardzo częsta pułapka początkujących — płatna subskrypcja przeglądarkowa (**ChatGPT Plus** lub **Claude Pro**) jest **całkowicie oddzielna od płatnego API deweloperskiego**! Aby wywołania SDK działały, musisz wygenerować klucz w konsoli API (`platform.openai.com` / `console.anthropic.com` / Google AI Studio), zasilić saldo prepaid (np. \$5–\$10) i ustawić twardy limit wydatków (*hard cap*).
2. **Błąd `429 Too Many Requests` na nowym koncie API:** świeże konta (Tier 1) mają niskie limity zapytań i tokenów na minutę (RPM/TPM). Nie wyłączaj ponowień — w Module 4 wdrożymy *exponential backoff* z *jitterem*, a w `AppSettings` już teraz trzymamy bezpiecznik `llm_max_concurrent_requests=5`.
3. **Błąd `port is already allocated` przy `docker compose up -d`:** jeśli na swoim komputerze masz już uruchomionego lokalnego Postgresa (`5432`) albo Redisa (`6379`), kontenery z `docker-compose.yml` nie wystartują na domyślnych portach. Zatrzymaj lokalną usługę systemową albo zmień mapowanie portów hosta w `docker-compose.yml` (np. `5433:5432`).

## Ćwiczenia

1. **Testowanie błędu startowego (*fail fast*):** W katalogu `00-srodowisko-i-narzedzia/code/02-konfiguracja-sekrety` uruchom w terminalu polecenie `LLM_MODE=live uv run python sprawdz_srodowisko.py` (bez podawania kluczy API). Sprawdź kod wyjścia (`echo $?`) oraz treść komunikatu na `stderr`. Następnie dodaj fałszywy klucz `LLM_MODE=live OPENAI_API_KEY=sk-demo uv run python sprawdz_srodowisko.py` i potwierdź, że w wyjściowym JSON-ie nie pojawił się ani jeden znak napisu `sk-demo`.
2. **Własny bezpiecznik dla kosztu pojedynczego wywołania:** Rozszerz `AppSettings` o pole `llm_max_single_call_usd: float = Field(default=0.25, gt=0.0, le=5.0)` oraz walidator modelu (`@model_validator(mode="after")`), który sprawdzi niezmiennik: `llm_max_single_call_usd` nie może przekraczać `llm_monthly_budget_usd`. Dopisz test jednostkowy potwierdzający odrzucenie sytuacji `llm_monthly_budget_usd=1.0` przy `llm_max_single_call_usd=2.0`.
3. **Analiza bezpieczeństwa (PR review):** W pull requeście widzisz kod:
   `logger.info("Inicjalizacja klienta z kluczem %s", settings.openai_api_key.get_secret_value()[:12])`
   Oceń tę linijkę: czy wypisywanie „tylko pierwszych 12 znaków” jest bezpieczne, czy nadal stwarza ryzyko? Co zalecisz autorowi PR-a w zamian?

<details>
<summary>Rozwiązania referencyjne</summary>

1. **Testowanie *fail fast*:**
   - Bez kluczy API skrypt kończy działanie kodem wyjścia `1` i wypisuje na `stderr`: `BŁĄD KONFIGURACJI: Tryb LLM_MODE=live wymaga ustawienia co najmniej jednego klucza: OPENAI_API_KEY, ANTHROPIC_API_KEY lub GEMINI_API_KEY.`
   - Z `OPENAI_API_KEY=sk-demo` skrypt zwraca kod `0`, ustawia `"aktywni_dostawcy": ["openai"]` i `"openai_ustawiony": true`, a sam napis `sk-demo` nie pojawia się nigdzie w wyjściu.

2. **Walidator spójności dwóch limitów budżetu:**
   ```python
   from typing import Self
   from pydantic import model_validator

   @model_validator(mode="after")
   def sprawdz_relacje_budzetow(self) -> Self:
       if self.llm_max_single_call_usd > self.llm_monthly_budget_usd:
           raise ValueError(
               "Limit pojedynczego wywołania nie może przekraczać budżetu miesięcznego."
           )
       return self
   ```
   Taki walidator uruchamia się po zwalidowaniu wszystkich pojedynczych pól (dlatego `mode="after"`) i ma pełny dostęp do `self` z typowanymi już wartościami `float`.

3. **Ocena logowania prefiksu klucza w PR review:**
   - Wypisywanie pierwszych 12 znaków nie jest dobrą praktyką: po pierwsze ujawnia typ konta/projektu (`sk-proj-...`) i zmniejsza entropię sekretu, po drugie kusi programistów do kopiowania wzorca `.get_secret_value()` w kolejnych logach, gdzie ktoś przez pomyłkę pominie wycinek `[:12]`.
   - Zamiast fragmentu klucza zalecamy logowanie wyłącznie flagi binarnej (`openai_ustawiony: True`) albo — jeśli zespół musi odróżniać dwa klucze podczas rotacji — krótkiego, nieodwracalnego skrótu SHA-256 pierwszych 8 znaków szesnastkowych (`hashlib.sha256(...).hexdigest()[:8]`), który jednoznacznie identyfikuje wersję klucza bez ujawniania żadnego fragmentu jego treści.

</details>

## Ściągawka

| Problem produkcyjny | Rozwiązanie w tym module | Mechanizm ochrony |
| :--- | :--- | :--- |
| Wyciek `.env` do Gita | `.gitignore` + wyłącznie `.env.example` w repo | Zablokowanie commitowania plików `.env*` |
| Wyciek klucza do logów i tracebacków | `SecretStr` w `pydantic-settings` | `repr()` i `str()` zawsze zwracają `'**********'` |
| Pusty klucz `OPENAI_API_KEY=` w `.env` | `@field_validator(..., mode="before")` | Konwersja pustych stringów na `None` przed walidacją |
| Nieskończona pętla agenta zjadająca kartę | Limity `Field(gt=0, le=500)` + hard cap w panelu API | Odrzucenie błędnej konfiguracji przy starcie + twardy sufit wydatków |
| Rozjazd kolejności zmiennych (lokalnie vs CI) | Hierarchia `BaseSettings` | Zmienne OS zawsze wygrywają nad lokalnym `.env` |
| Zbyt ciężkie lokalne środowisko Docker | Profile w `docker-compose.yml` | Lekkie trio (~0,5 GB RAM) domyślnie, Langfuse na żądanie (`--profile observability`) |

## Podsumowanie

1. Konfiguracja aplikacji LLM jest elementem bezpieczeństwa finansowego: brak twardych limitów na koncie dostawcy i w kodzie potrafi zamienić prosty błąd pętli w rachunek na tysiące dolarów w jedną noc.
2. `pydantic-settings` wymusza podejście *fail fast* — błędny typ, ujemny budżet lub brak klucza w trybie `live` zatrzymują proces przy starcie zamiast psuć obsługę klienta w runtime.
3. Typ `SecretStr` eliminuje najczęstszy kanał wycieku sekretów do logów, a test mutacyjny udowodnił, że jego zastąpienie zwykłym `str` natychmiast odsłania klucz w `repr()`.
4. Nasz plik `docker-compose.yml` daje kompletny lokalny odpowiednik chmurowego stosu AI (Postgres `pgvector`, Qdrant, Redis, profil Langfuse), przy czym w testach jednostkowych świadomie izolujemy logikę od kontenerów za pomocą interfejsów.

---

**Poprzednia lekcja:** [1. Nowoczesny Python z `uv`, `ruff` i `mypy`](01-nowoczesny-python-uv-ruff-mypy.md) · **Następny moduł:** [Moduł 1: Python od zera dla programisty — model pamięci, idiomy, `typing`, `Pydantic v2`, `pytest`](../01-python-podstawy-i-pydantic/README.md) · [Spis treści modułu](README.md) · [Spis treści serii](../README.md)
