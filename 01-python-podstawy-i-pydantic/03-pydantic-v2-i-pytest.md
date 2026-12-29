---
id: llm-eng-01-03
title: Pydantic v2 pod spodem i testowanie inżynierskie w pytest
difficulty: Średni
section: Część I — Wbudowany kurs: Produkcyjny Python dla AI / LLM Engineera
prerequisites:
  - 02-generatory-dekoratory-i-system-typow.md
---

# 3. `Pydantic v2` pod spodem (Rust, dyskryminowane unie, JSON Schema) i `pytest`

## Informacje o module

- **Poziom trudności:** Średni.
- **Wymagania wstępne:** [Lekcja 2: Generatory, dekoratory i system typów](02-generatory-dekoratory-i-system-typow.md). Nie musisz znać wcześniejszej wersji `Pydantic v1` ani frameworków testowych Pythona.
- **Cele nauki:** Po tej lekcji potrafisz:
  1. Wyjaśnić, jak działa `Pydantic v2` pod spodem (kompilacja schematu walidacji do silnika `pydantic-core` w Rust) i kiedy użyć `BaseModel`, a kiedy `dataclass`.
  2. Zbudować ścisły kontrakt konfiguracji i **dyskryminowaną unię** (*discriminated union*) dla zdarzeń strumienia LLM i wywołań narzędzi z walidacją w czasie $O(1)$, własnymi walidatorami (`@field_validator`, `@model_validator`) i eksportem `JSON Schema`.
  3. Bezpiecznie parsować surowe, niedoskonałe wyjścia tekstowe modeli LLM (`validate_json` + czyszczenie bloków Markdown + obsługa *dead-letter* dla uszkodzonych linii JSONL).
  4. Pisać utrzymywalne testy inżynierskie w `pytest` z użyciem `fixtures`, `@pytest.mark.parametrize`, `pytest.raises` oraz weryfikować je testem mutacyjnym.

---

Jeśli miałbyś zapamiętać tylko jedną bibliotekę ze współczesnego Pythona przed rozpoczęciem pracy jako LLM Engineer, bez wahania byłby to **`Pydantic v2`**. To nie jest kolejny drobny walidator formularzy: na `Pydantic v2` stoją bezpośrednio `FastAPI` (walidacja żądań i odpowiedzi HTTP), oficjalne SDK `openai` i `anthropic` (parsowanie *Structured Outputs*), `pydantic-settings` (konfiguracja z Modułu 0), `PydanticAI` (walidacja argumentów i wyników agentów) oraz `LangGraph` (typ stanu grafu).

W poprzedniej lekcji zaznaczyliśmy twardą granicę: `mypy --strict` sprawdza Twój kod przed uruchomieniem, ale w czasie wykonania interpreter Pythona ignoruje adnotacje typów. Gdy Twój serwis dostaje JSON od użytkownika albo tekst wygenerowany przez model LLM, `mypy` nie ma nad tym żadnej kontroli. Tę lukę zamyka `Pydantic v2` — wykorzystując te same adnotacje typów Pythona do **błyskawicznej walidacji w czasie wykonania** oraz automatycznego generowania **JSON Schema**, które wysyłasz w żądaniu do OpenAI, Claude'a lub Gemini. W drugiej części lekcji poznasz warsztat `pytest` (`fixtures`, `parametrize`, `pytest.raises`), budując i testując projekt podsumowujący cały Moduł 1: typowany parser konfiguracji modeli i ekstraktor zdarzeń JSONL.

## 1. `Pydantic v2` pod spodem: dlaczego walidacja w Rust rządzi AI

Pierwsza generacja `Pydantic v1` była napisana w czystym Pythonie: dla każdego pola obiektu interpreter wywoływał łańcuch funkcji pythonowych, co przy walidacji kilkudziesięciu tysięcy rekordów z logów albo zdarzeń strumienia SSE potrafiło zjadać cenne milisekundy CPU. W **`Pydantic v2`** architektura została przepisana od fundamentu. Gdy Python definiuje klasę dziedziczącą po `BaseModel`, `Pydantic` analizuje raz adnotacje typów (np. `int`, `Literal["openai", "anthropic", "google"]`, `Field(ge=0.0, le=2.0)`) i kompiluje je do wewnętrznego drzewa walidatorów **`pydantic-core`** napisanego w języku **Rust**.

Co to oznacza w praktyce?
1. **Bezpośrednie parsowanie JSON → obiekt bez pośredniego `json.loads()`:** kiedy wywołujesz `model_validate_json(surowy_tekst)` albo `TypeAdapter.validate_json(surowy_tekst)`, silnik w Rust parsuje bajty UTF-8 za pomocą `jiter` (szybkiego parsera JSON w Rust) i w tym samym przebiegu waliduje pola oraz ograniczenia zakresów, pomijając tworzenie pośrednich słowników Pythona. Dla pojedynczego zdarzenia SSE (ok. 150 bajtów JSON) walidacja w `pydantic-core` zajmuje około **1–3 mikrosekund** — na jednym rdzeniu CPU możesz zwalidować kilkaset tysięcy zdarzeń na sekundę.
2. **Jedno źródło prawdy dla Pythona, `mypy` i API modeli LLM:** definiujesz klasę raz, a z niej automatycznie wynikają: sprawdzanie statyczne przez `mypy`, walidacja w runtime przez Rust oraz gotowy dokument JSON Schema (`model_json_schema()` / `TypeAdapter.json_schema()`), który wymusza strukturę odpowiedzi w *Structured Outputs* u OpenAI, Anthropic i Google.

Kiedy **nie** używać `Pydantic`? W ciasnych pętlach numerycznych po milionach liczb lub wektorów (tam miejsce ma `numpy`) oraz dla prostych, wyłącznie wewnętrznych struktur przekazywanych między własnymi funkcjami bez kontaktu z zewnętrznym JSON-em (tam wystarcza lżejszy `@dataclass(frozen=True, slots=True)`).

> **W produkcji:** W `Pydantic v2` domyślną polityką dla nieznanych pól w JSON-ie jest `extra="ignore"`, co oznacza, że literówka w konfiguracji (np. `"temperatra": 0.5` zamiast `"temperatura": 0.5`) zostanie po cichu zignorowana, a aplikacja użyje domyślnej wartości `0.0`! W modelach konfiguracji i argumentów narzędzi agentowych **zawsze** ustawiaj `model_config = ConfigDict(frozen=True, extra="forbid")`, żeby każda literówka rzucała natychmiastowy `ValidationError`.

## 2. Walidatory i dyskryminowane unie (*Discriminated Unions*)

W prawdziwych aplikacjach LLM wiele kontraktów ma dwa poziomy reguł: ograniczenia pojedynczego pola oraz zależności między kilkoma polami naraz. W naszym projekcie `code/03-pydantic-pytest/ekstraktor_zdarzen.py` widać oba mechanizmy w klasie `KonfiguracjaModelu`:
- **`@field_validator("nazwa_modelu")`** czyści białe znaki i odrzuca spacje w identyfikatorze modelu.
- **`@model_validator(mode="after")`** uruchamia się po zwalidowaniu wszystkich pojedynczych pól i wymusza regułę domenową znaną z pracy z modelami rozumującymi (*reasoning models*): jeśli `tryb_rozumowania=True`, to `temperatura` musi wynosić `0.0` (w przeciwnym razie dostawca API odrzuci żądanie błędem HTTP 400).

Drugim potężnym narzędziem, z którego będziemy korzystać od Modułu 2 (streaming SSE w `FastAPI`) aż po Moduł 17 (projekt flagowy), jest **dyskryminowana unia** (ang. *discriminated union*). Wyobraź sobie strumień zdarzeń z serwera AI, w którym każda linia może być jednym z trzech typów: kolejnym tokenem tekstu (`ZdarzenieToken`), prośbą o wywołanie narzędzia (`ZdarzenieWywolanieNarzedzia`) albo podsumowaniem zakończenia (`ZdarzenieKoniec`).

Gdybyś użył zwykłej unii `ZdarzenieToken | ZdarzenieWywolanieNarzedzia | ZdarzenieKoniec` bez dyskryminatora, przy każdym niepoprawnym obiekcie walidator musiałby po kolei próbować dopasować wszystkie 3 schematy (czas $O(K)$ dla $K$ wariantów) i w razie błędu zwrócić wielostronicowy komunikat z błędami ze wszystkich wariantów naraz — koszmar do debugowania i kosztowny do przekazania modelowi LLM jako informacja zwrotna do poprawy!

Z dyskryminatorem:

```python
ZdarzenieStrumienia = Annotated[
    ZdarzenieToken | ZdarzenieWywolanieNarzedzia | ZdarzenieKoniec,
    Field(discriminator="typ"),
]
```

`pydantic-core` buduje tablicę skoku po stałym polu `typ` (`Literal["token"]`, `Literal["tool_call"]`, `Literal["done"]`). W czasie **$O(1)$** zagląda do pola `"typ"`, od razu wybiera dokładnie jeden schemat i zgłasza precyzyjny błąd wyłącznie dla tego jednego wariantu (albo jasny komunikat o nieznanym dyskryminatorze). Co równie ważne, `TypeAdapter(ZdarzenieStrumienia).json_schema()` eksportuje pełny blok `"discriminator": {"propertyName": "typ", "mapping": {...}}`, który dokumentacja OpenAPI i silniki *Structured Outputs* rozumieją natywnie.

## 3. Odporne parsowanie wyjść LLM i wzorzec *dead-letter*

Nawet jeśli poprosisz model w prompcie o „czysty JSON bez żadnego dodatkowego tekstu”, mniejsze lub starsze modele nadal potrafią owinąć poprawny JSON w blok kodu Markdown (` ```json ... ``` `). Jeśli wrzucisz taki napis prosto do `validate_json`, parser odrzuci go na pierwszym znaku `` ` ``. Dlatego w `ekstraktor_zdarzen.py` rozdzielamy dwa proste, łatwe do przetestowania kroki: najpierw `wyciagnij_json_z_odpowiedzi_llm` zdejmuje ewentualne ogrodzenie Markdown (jeśli go nie ma, zwraca przycięty oryginał), a dopiero potem `ADAPTER_ZDARZEN.validate_json(...)` twardo weryfikuje składnię i schemat w Rust.

Drugi ważny wzorzec produkcyjny to **kolejka błędnych rekordów (*dead-letter*)** w funkcji `wczytaj_zdarzenia_jsonl`. Podczas nocnego przetwarzania 100 000 logów sesji albo odpowiedzi z Batch API jedna uszkodzona linia (np. ucięta odpowiedź LLM z powodu `max_tokens`) **nie może** wywrócić całego zadania po 40 minutach pracy. Zamiast przerywać pętlę albo po cichu ignorować awarię, zapisujemy poprawne obiekty do listy `poprawne`, a każdą odrzuconą linię wraz z jej numerem i szczegółem `ValidationError` zbieramy do listy `bledy` (którą na produkcji zapisujesz do pliku `dead_letter.jsonl` i monitorujesz w metrykach).

## 4. Testowanie inżynierskie w `pytest` i test mutacyjny

Jeśli znasz `testing.T` i *table-driven tests* w Go, `pytest` wyda Ci się wyjątkowo naturalny — a nawet wygodniejszy dzięki mniejszej ilości szablonowego kodu:
- **Zwykłe `assert` z introspekcją AST:** nie potrzebujesz metod `assertEqual` ani `assertIn`. `pytest` przepisuje w locie wyrażenia `assert` i w razie porażki drukuje dokładny diff obu stron.
- **`@pytest.fixture` + wbudowane `tmp_path`:** zamiast tworzyć i ręcznie usuwać pliki tymczasowe w każdym teście, wstrzykujesz gotowe dane przez nazwę parametru funkcji testowej (np. `plik_zdarzen_jsonl: Path`). Wbudowany `tmp_path` tworzy izolowany katalog tymczasowy na dysku i sprząta go po teście.
- **`@pytest.mark.parametrize`:** bezpośredni odpowiednik *table-driven tests* z Go. Jedna funkcja testowa z listą 3 krotek wejście–oczekiwany typ generuje 3 niezależne przypadki testowe w raporcie `pytest -v`.
- **`pytest.raises(TypWyjatku, match="fragment")`:** weryfikuje nie tylko to, że kod rzucił wyjątek, ale również to, że był to dokładnie ten konkretny powód błędu (parametr `match` chroni przed przypadkowym złapaniem innego `ValidationError` z zupełnie innego pola!).
- **`monkeypatch`:** (użyty już w Module 0) bezpiecznie podmienia zmienne środowiskowe lub funkcje na czas jednego testu i zawsze przywraca stan pierwotny po jego zakończeniu.

## 5. Kompletny projekt podsumowujący Moduł 1 i weryfikacja

Poniżej znajduje się cały projekt końcowy Modułu 1 z katalogu `code/03-pydantic-pytest/`.

```toml
# plik: 03-pydantic-pytest/pyproject.toml
[project]
name = "m01-pydantic-pytest"
version = "0.1.0"
description = "Moduł 1, Lekcja 3: Pydantic v2, dyskryminowane unie, JSON Schema i pytest."
requires-python = ">=3.12"
dependencies = [
    "pydantic>=2.10.0",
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
# plik: 03-pydantic-pytest/ekstraktor_zdarzen.py
"""Typowany parser konfiguracji modeli i ekstraktor zdarzeń JSONL oparty na Pydantic v2."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, field_validator, model_validator


class KonfiguracjaModelu(BaseModel):
    """Ścisły kontrakt konfiguracji modelu LLM wczytywany z JSON/YAML."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    dostawca: Literal["openai", "anthropic", "google"]
    nazwa_modelu: str = Field(min_length=2, max_length=80)
    temperatura: float = Field(default=0.0, ge=0.0, le=2.0)
    max_tokenow_wyjscia: int = Field(default=1024, ge=1, le=64_000)
    limit_kosztu_usd: float = Field(default=0.50, gt=0.0, le=50.0)
    tryb_rozumowania: bool = False

    @field_validator("nazwa_modelu")
    @classmethod
    def usun_biale_znaki(cls, wartosc: str) -> str:
        oczyszczona = wartosc.strip()
        if " " in oczyszczona:
            raise ValueError("Identyfikator modelu nie może zawierać spacji.")
        return oczyszczona

    @model_validator(mode="after")
    def sprawdz_regule_rozumowania(self) -> Self:
        if self.tryb_rozumowania and self.temperatura != 0.0:
            raise ValueError(
                "W trybie rozumowania wymagana jest deterministyczna temperatura 0.0."
            )
        return self


class ZdarzenieToken(BaseModel):
    """Zdarzenie strumienia SSE: kolejny fragment tekstu."""

    typ: Literal["token"] = "token"
    tekst: str = Field(min_length=1)


class ZdarzenieWywolanieNarzedzia(BaseModel):
    """Zdarzenie strumienia SSE: model prosi o wywołanie narzędzia."""

    typ: Literal["tool_call"] = "tool_call"
    nazwa_narzedzia: str = Field(pattern=r"^[a-z][a-z0-9_]{1,40}$")
    argumenty: dict[str, object]


class ZdarzenieKoniec(BaseModel):
    """Zdarzenie strumienia SSE: zakończenie generacji ze statystyką tokenów."""

    typ: Literal["done"] = "done"
    tokeny_wejsciowe: int = Field(ge=0)
    tokeny_wyjsciowe: int = Field(ge=0)


ZdarzenieStrumienia = Annotated[
    ZdarzenieToken | ZdarzenieWywolanieNarzedzia | ZdarzenieKoniec,
    Field(discriminator="typ"),
]

ADAPTER_ZDARZEN: TypeAdapter[ZdarzenieStrumienia] = TypeAdapter(ZdarzenieStrumienia)

_FENCE_JSON_RE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL)


def wyciagnij_json_z_odpowiedzi_llm(surowy_tekst: str) -> str:
    """Usuwa opcjonalne ogrodzenie markdown (```json ... ```), jeśli model je dopisał."""
    dopasowanie = _FENCE_JSON_RE.search(surowy_tekst)
    if dopasowanie:
        return dopasowanie.group(1).strip()
    return surowy_tekst.strip()


def parsuj_zdarzenie_llm(surowy_tekst: str) -> ZdarzenieStrumienia:
    """Waliduje surową odpowiedź tekstową modelu bezpośrednio przez rdzeń pydantic-core."""
    czysty_json = wyciagnij_json_z_odpowiedzi_llm(surowy_tekst)
    return ADAPTER_ZDARZEN.validate_json(czysty_json)


def wczytaj_zdarzenia_jsonl(sciezka: Path) -> tuple[list[ZdarzenieStrumienia], list[str]]:
    """Przetwarza plik JSONL, rozdzielając poprawne zdarzenia od błędnych linii (dead-letter)."""
    poprawne: list[ZdarzenieStrumienia] = []
    bledy: list[str] = []

    with sciezka.open("r", encoding="utf-8") as plik:
        for nr_linii, linia in enumerate(plik, start=1):
            oczyszczona = linia.strip()
            if not oczyszczona:
                continue
            try:
                poprawne.append(ADAPTER_ZDARZEN.validate_json(oczyszczona))
            except Exception as err:
                bledy.append(f"Linia {nr_linii}: {err}")
    return poprawne, bledy


def pokaz_schemat_json() -> str:
    """Eksportuje JSON Schema dla dyskryminowanej unii (gotowy pod Structured Outputs)."""
    return json.dumps(ADAPTER_ZDARZEN.json_schema(), ensure_ascii=False, indent=2)


if __name__ == "__main__":
    print(pokaz_schemat_json())
```

```python
# plik: 03-pydantic-pytest/test_ekstraktor_zdarzen.py
"""Testy inżynierskie w pytest: fixtures, parametrize, walidacja Pydantic v2 i JSON Schema."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from ekstraktor_zdarzen import (
    KonfiguracjaModelu,
    ZdarzenieKoniec,
    ZdarzenieToken,
    ZdarzenieWywolanieNarzedzia,
    parsuj_zdarzenie_llm,
    pokaz_schemat_json,
    wczytaj_zdarzenia_jsonl,
)


@pytest.fixture
def plik_zdarzen_jsonl(tmp_path: Path) -> Path:
    sciezka = tmp_path / "strumien.jsonl"
    linie = [
        '{"typ": "token", "tekst": "Cześć"}',
        '{"typ": "tool_call", "nazwa_narzedzia": "szukaj_w_rag", "argumenty": {"k": 5}}',
        '{"typ": "token", "tekst": ""}',  # Błąd: pusty tekst (min_length=1)
        '{"typ": "nieznany", "x": 1}',  # Błąd: nieznany dyskryminator
        '{"typ": "done", "tokeny_wejsciowe": 1200, "tokeny_wyjsciowe": 85}',
    ]
    sciezka.write_text("\n".join(linie) + "\n", encoding="utf-8")
    return sciezka


@pytest.mark.parametrize(
    ("surowy", "oczekiwany_typ"),
    [
        ('{"typ": "token", "tekst": "A"}', ZdarzenieToken),
        (
            '```json\n'
            '{"typ": "tool_call", "nazwa_narzedzia": "pobierz_kurs", "argumenty": {}}\n'
            '```',
            ZdarzenieWywolanieNarzedzia,
        ),
        ('{"typ": "done", "tokeny_wejsciowe": 10, "tokeny_wyjsciowe": 2}', ZdarzenieKoniec),
    ],
)
def test_parsuj_zdarzenie_rozpoznaje_wariant_unii(
    surowy: str,
    oczekiwany_typ: type[object],
) -> None:
    zdarzenie = parsuj_zdarzenie_llm(surowy)
    assert isinstance(zdarzenie, oczekiwany_typ)


def test_konfiguracja_odrzuca_nieznane_pola_i_bledna_temperature() -> None:
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        KonfiguracjaModelu.model_validate(
            {
                "dostawca": "anthropic",
                "nazwa_modelu": "claude-sonnet-4",
                "literowka_pola": True,
            }
        )

    with pytest.raises(ValidationError, match="deterministyczna temperatura"):
        KonfiguracjaModelu(
            dostawca="openai",
            nazwa_modelu="o3-mini",
            temperatura=0.7,
            tryb_rozumowania=True,
        )


def test_wczytaj_zdarzenia_jsonl_oddziela_bledne_rekordy(plik_zdarzen_jsonl: Path) -> None:
    poprawne, bledy = wczytaj_zdarzenia_jsonl(plik_zdarzen_jsonl)
    assert len(poprawne) == 3
    assert len(bledy) == 2
    assert "Linia 3:" in bledy[0]
    assert "Linia 4:" in bledy[1]


def test_eksport_json_schema_zawiera_dyskryminator() -> None:
    schemat = json.loads(pokaz_schemat_json())
    assert schemat["discriminator"]["propertyName"] == "typ"
    assert set(schemat["discriminator"]["mapping"].keys()) == {"token", "tool_call", "done"}
```

Uruchomienie weryfikacji w katalogu `01-python-podstawy-i-pydantic/code/03-pydantic-pytest`:

```bash
cd 01-python-podstawy-i-pydantic/code/03-pydantic-pytest
uv sync
uv run ruff check .
uv run mypy .
uv run pytest -v
```

Wszystkie 6 testów (w tym 3 parametryzowane warianty dyskryminowanej unii) przeszło w `0.31s` na `pydantic==2.14.4` i `pydantic-core==2.50.5`. W **teście mutacyjnym** zmieniliśmy `extra="forbid"` na `extra="ignore"` w `KonfiguracjaModelu`. Test `test_konfiguracja_odrzuca_nieznane_pola_i_bledna_temperature` natychmiast to wykrył (`Failed: DID NOT RAISE ValidationError`), potwierdzając, że bez `extra="forbid"` literówki w plikach konfiguracji modeli przechodziłyby niezauważone (szczegóły w [dzienniku weryfikacji](weryfikacja/03-pydantic-v2-i-pytest.md)).

## Ćwiczenia

1. **Czwarty wariant dyskryminowanej unii:** Dodaj klasę `ZdarzenieBlad(BaseModel)` z polami `typ: Literal["error"] = "error"`, `kod: int = Field(ge=400, le=599)` oraz `komunikat: str = Field(min_length=1)`. Podepnij ją do `ZdarzenieStrumienia`, dodaj przypadek do `@pytest.mark.parametrize` i zaktualizuj test schematu JSON tak, aby sprawdzał 4 klucze dyskryminatora.
2. **Wyłapywanie błędu typu vs konwersja (*strict mode*):** Sprawdź, co się stanie, gdy przekażesz `{"typ": "done", "tokeny_wejsciowe": "1200", "tokeny_wyjsciowe": "85"}` (liczby jako napisy!) do `ZdarzenieKoniec.model_validate(...)` domyślnie, a co się stanie po dodaniu `model_config = ConfigDict(strict=True)`. Wyjaśnij, w jakiej sytuacji chcesz automatycznej koercji (`strict=False`), a w jakiej twardego `strict=True`.
3. **Analiza błędu z produkcji:** Dlaczego w `wczytaj_zdarzenia_jsonl` użyliśmy `except Exception as err:` zamiast zawęzić go do `ValidationError`? Czy da się zawęzić blok `except` bezpieczniej i czy `validate_json` rzuca `json.JSONDecodeError`, czy również `ValidationError`? Sprawdź to na zepsutym JSON-ie `{niepoprawny`!

<details>
<summary>Rozwiązania referencyjne</summary>

1. **Dodanie `ZdarzenieBlad`:**
   - Zdefiniuj klasę `ZdarzenieBlad(BaseModel)` z `typ: Literal["error"] = "error"`, `kod: int = Field(ge=400, le=599)` i `komunikat: str = Field(min_length=1)`.
   - Rozszerz alias `ZdarzenieStrumienia` o `| ZdarzenieBlad`.
   - `ADAPTER_ZDARZEN.json_schema()` automatycznie doda `"error"` do `discriminator.mapping`, bez ręcznego pisania ani jednej linijki schematu JSON.

2. **Tryb koercji vs `strict=True`:**
   - Domyślnie (`strict=False`) `Pydantic v2` konwertuje bezpiecznie napis `"1200"` na `int(1200)` — to bardzo pomocne przy danych ze zmiennych środowiskowych lub wyjść LLM, gdzie model czasem ubiera liczbę w cudzysłów.
   - Z `ConfigDict(strict=True)` napis `"1200"` zostaje odrzucony (`Input should be a valid integer`) — warto to włączać w wewnętrznych API finansowych lub gdy chcesz zapobiec cichej konwersji `True` → `1` lub `12.0` → `12`.

3. **Co dokładnie rzuca `validate_json` przy uszkodzonej składni:**
   - `pydantic-core` zawija błąd składni JSON bezpośrednio w `pydantic.ValidationError` (z typem błędu `json_invalid`), a nie w standardowy `json.JSONDecodeError`!
   - Możesz więc bezpiecznie zawęzić obsługę w `wczytaj_zdarzenia_jsonl` do `except ValidationError as err:`, dzięki czemu prawdziwe błędy programistyczne (jak `MemoryError` czy `OSError`) nie zostaną ukryte jako „błędna linia pliku”.

</details>

## Ściągawka

| Element `Pydantic v2` / `pytest` | Zastosowanie w LLM Engineeringu | Złota zasada |
| :--- | :--- | :--- |
| `ConfigDict(frozen=True, extra="forbid")` | Konfiguracja modeli, argumenty narzędzi | Łapie literówki w JSON-ie zamiast je ignorować |
| `@field_validator` / `@model_validator` | Reguły pojedynczego pola vs relacje między polami | Zwracaj `Self` w `mode="after"` dla pełnego `mypy` |
| `Field(discriminator="typ")` | Zdarzenia SSE, wielowariantowe narzędzia agenta | Walidacja $O(1)$ i czyste komunikaty błędów |
| `validate_json(...)` | Parsowanie odpowiedzi LLM i plików JSONL | Parsuje i waliduje w Rust w jednym przebiegu |
| `json_schema()` / `model_json_schema()` | Generowanie kontraktu pod *Structured Outputs* | Jedno źródło prawdy dla Pythona i dostawców API |
| `@pytest.mark.parametrize` + `tmp_path` | Testy tabelaryczne i izolowane operacje na plikach | Łącz z `pytest.raises(..., match=...)` |

## Podsumowanie

1. `Pydantic v2` przenosi ciężar parsowania JSON i walidacji do skompilowanego rdzenia `pydantic-core` w Rust, zamykając lukę między statycznym `mypy` a nieprzewidywalnymi danymi przychodzącymi z HTTP i modeli LLM.
2. Dyskryminowane unie (`Field(discriminator="typ")`) pozwalają rozróżniać zdarzenia strumienia i wywołania narzędzi w czasie $O(1)$ i automatycznie eksportować kompletny `JSON Schema`.
3. `extra="forbid"` chroni konfigurację i kontrakty przed cichym ignorowaniem literówek — co potwierdził nasz test mutacyjny — a wzorzec *dead-letter* zabezpiecza potoki JSONL przed wywróceniem całego zadania przez jedną uszkodzoną linię.
4. `pytest` z `fixtures`, `tmp_path`, `parametrize` i `pytest.raises(..., match=...)` daje Ci od Modułu 1 produkcyjny warsztat testowy, na którym zbudujemy testy sieciowe `respx`, agentów i bramki CI w kolejnych modułach.

---

**Poprzednia lekcja:** [2. Generatory (`yield`), dekoratory i system typów (`Protocol`, PEP 695, `slots`)](02-generatory-dekoratory-i-system-typow.md) · **Następny moduł:** [Moduł 2: Asynchroniczny Python produkcyjny — GIL, `asyncio`, `httpx`, `FastAPI` (SSE), `numpy`/`pandas`](../02-python-async-fastapi-dane/README.md) · [Spis treści modułu](README.md) · [Spis treści serii](../README.md)
