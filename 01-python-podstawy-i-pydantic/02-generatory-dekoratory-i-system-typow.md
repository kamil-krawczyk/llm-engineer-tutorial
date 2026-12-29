---
id: llm-eng-01-02
title: Generatory, dekoratory i system typów (Protocol, PEP 695, slots)
difficulty: Średni
section: Część I — Wbudowany kurs: Produkcyjny Python dla AI / LLM Engineera
prerequisites:
  - 01-model-pamieci-mutowalnosc-i-zasoby.md
---

# 2. Generatory (`yield`), dekoratory i system typów (`Protocol`, PEP 695, `slots`)

## Informacje o module

- **Poziom trudności:** Średni.
- **Wymagania wstępne:** [Lekcja 1: Model pamięci CPythona i mutowalność](01-model-pamieci-mutowalnosc-i-zasoby.md). Nie musisz znać zaawansowanych metaklas ani deskryptorów — skupiamy się wyłącznie na czterech mechanizmach Pythona, które pojawiają się w każdym produkcyjnym frameworku AI (`FastAPI`, `PydanticAI`, `LangGraph`, `Langfuse`).
- **Cele nauki:** Po tej lekcji potrafisz:
  1. Wyjaśnić, jak działa maszyna stanów generatora (`yield`) pod spodem i udowodnić pomiarem `tracemalloc`, że strumieniowanie JSONL zużywa setki razy mniej RAM niż wczytywanie do listy.
  2. Napisać własny parametryzowany dekorator z zachowaniem sygnatury i metadanych (`@functools.wraps`, `ParamSpec`) oraz zrozumieć, co psuje brak `wraps` w `FastAPI` i definicjach narzędzi LLM.
  3. Zastosować `Protocol` (*structural subtyping* jak interfejsy w Go), typy generyczne PEP 695 (`class WynikLLM[T]`), `Literal`, `Annotated` oraz `@dataclass(frozen=True, slots=True)` i policzyć ich zysk pamięciowy.

---

Kiedy otworzysz kod dowolnego nowoczesnego frameworka AI w Pythonie — czy to `FastAPI`, `PydanticAI`, `Langfuse`, czy klienta OpenAI — natychmiast zobaczysz trzy konstrukcje, które bez zrozumienia pod spodem wyglądają jak czarna magia: funkcje ze słowem `yield`, znaki `@dekorator` wiszące nad definicjami funkcji oraz adnotacje typu `Annotated[int, ...]` i `Protocol`. Wiele poradników każe Ci je po prostu kopiować bez tłumaczenia, co kończy się bezradnością przy pierwszym błędzie `mypy`, wycieku pamięci na dużym pliku JSONL albo tajemniczym zniknięciu dokumentacji narzędzia dla agenta LLM.

W tej lekcji rozłożymy każdą z tych konstrukcji na proste mechanizmy CPythona. Zmierzymy na żywo, że zamiana listy na generator przy przetwarzaniu 20 000 rekordów JSONL obniża szczytowe zużycie RAM **429,8-krotnie** (z ponad 10 MiB do 23,5 KiB), napiszemy w pełni typowany dekorator pomiaru latencji i pokażemy, dlaczego w świecie Pythona `Protocol` daje dokładnie taką samą czystość architektury jak interfejsy w Go.

## 1. Generatory (`yield`) i dlaczego strumienie LLM nie trafiają do listy

Wyobraź sobie dwa typowe zadania inżyniera LLM: po pierwsze, wczytujesz z dysku 5 GB logów produkcyjnych albo zbioru treningowego JSONL (kilka milionów linii), żeby policzyć tokeny i odfiltrować błędne przykłady; po drugie, odbierasz z API modelu strumień 1 500 tokenów i przekazujesz je na bieżąco użytkownikowi. Jeśli funkcja używa zwykłego `return lista`, musi najpierw wczytać, sparsować i przechować w pamięci RAM **wszystkie** elementy naraz, zanim zwróci pierwszy wynik. Przy 5 GB pliku JSONL proces Pythona zużyje 15–25 GB RAM (bo każdy słownik Pythona ma narzut obiektów `PyObject` 3–5× większy niż surowy tekst na dysku) i wyleci z błędem OOM (*Out Of Memory*) w kontenerze Docker.

**Generator** rozwiązuje ten problem przez **leniwe przetwarzanie** (*lazy evaluation*). Gdy ciało funkcji zawiera słowo kluczowe `yield`, wywołanie tej funkcji w ogóle nie wykonuje jeszcze jej kodu — zwraca lekki obiekt generatora (ok. 200 bajtów), który przechowuje zamrożoną ramkę stosu funkcji (*frame object*: wskaźnik instrukcji i bieżące zmienne lokalne). Za każdym razem, gdy konsument (np. pętla `for` albo funkcja `sum(...)`) zażąda kolejnego elementu przez `next(gen)`, CPython wznawia wykonanie funkcji dokładnie od ostatniego `yield`, liczy jeden rekord, oddaje go i z powrotem usypia ramkę. Gdy pętla przejdzie do następnego kroku, poprzedni słownik traci ostatnią referencję (`ob_refcnt == 0`) i jego pamięć jest natychmiast zwalniana!

```mermaid
flowchart LR
    F["Plik JSONL na dysku (np. 20 000 linii)"] -->|"czyta 1 linię"| G["Generator strumieniuj_jsonl (yield)"]
    G -->|"1 obiekt dict w RAM (~1 KiB)"| S["Konsument: sum(...)"]
    S -->|"zwalnia poprzedni dict"| G
```

W naszym projekcie `code/02-generatory-typy/strumien_i_protokoly.py` zmierzyliśmy tę różnicę dokładnie za pomocą wbudowanego modułu `tracemalloc` dla 20 000 rekordów JSONL (po 120 znaków tekstu w każdym). Oto prawdziwe liczby z tej maszyny:
- **Generator (`strumieniuj_jsonl`):** szczytowe zużycie RAM wyniosło **23,5 KiB** — praktycznie stałe $O(1)$ (bufor pliku + pojedynczy parsowany słownik), niezależnie od tego, czy plik ma 20 000 czy 20 000 000 linii.
- **Lista (`wczytaj_caly_jsonl_do_listy`):** szczytowe zużycie RAM wyniosło **10 097,6 KiB** (~10 MiB), rosnąc liniowo $O(N)$ z liczbą linii.
- **Redukcja szczytowego zużycia pamięci:** **429,8×** mniej RAM dla identycznego wyniku końcowego.

Kiedy **nie** używać generatora? Generator jest jednorazowym strumieniem (*single-pass iterator*): po przejściu przez niego do końca jest pusty, nie ma długości `len(gen)` i nie pozwala indeksować `gen[42]` ani sortować w miejscu. Jeśli musisz przejść po zbiorze danych wielokrotnie (np. przetasować mały zbiór 200 przykładów ewaluacyjnych i porównać je z 3 modelami), świadomie zmaterializuj go do listy (`dane = list(strumieniuj_jsonl(...))`).

> **Pułapka:** Jednym z najczęstszych błędów początkujących jest przekazanie tego samego generatora do dwóch kolejnych pętli: pierwsza pętla go wyczerpuje, a druga wykonuje się 0 razy bez żadnego błędu i po cichu zwraca `0` albo pusty raport ewaluacji. Jeśli funkcja przyjmuje strumień, który wolno przejść raz, oznacz jej parametr jako `Iterator[T]` lub `Iterable[T]`; jeśli wymaga wielokrotnego dostępu i `len()`, przyjmuj `Sequence[T]`.

## 2. Argumenty nazwane, `*args` i `**kwargs`

Zanim przejdziemy do dekoratorów, musisz dobrze rozumieć, jak Python przekazuje argumenty do funkcji, bo dekoratory w całym ekosystemie AI opierają się na rozpakowywaniu `*args` i `**kwargs`.

W Pythonie funkcję `def generuj(prompt: str, temperatura: float = 0.0, max_tokenow: int = 512)` możesz wywołać pozycyjnie (`generuj("Cześć", 0.2)`) albo przez argumenty nazwane (*keyword arguments*: `generuj(prompt="Cześć", max_tokenow=256)`). Dobra praktyka w funkcjach konfiguracji LLM o wielu parametrach to wstawienie gwiazdki `*` w sygnaturze (`def generuj(prompt: str, *, temperatura: float = 0.0)`), co wymusza na wywołującym podawanie opcjonalnych parametrów wyłącznie po nazwie — eliminuje to ryzyko pomylenia kolejności dwóch liczb `float` (np. `temperatura` vs `top_p`).

Z kolei w definicji funkcji owijającej:
- `*args` zbiera dowolną liczbę nieznanych argumentów pozycyjnych do niemutowalnej krotki (`tuple`),
- `**kwargs` zbiera dowolną liczbę nieznanych argumentów nazwanych do słownika (`dict[str, Any]`).

Przy przekazywaniu ich dalej do owiniętej funkcji robisz operację odwrotną: `funkcja(*args, **kwargs)` rozpakowuje krotkę z powrotem na argumenty pozycyjne, a słownik na argumenty nazwane. Dzięki temu jedna funkcja owijająca (np. mierząca czas wywołania albo dodająca span do Langfuse) potrafi przezroczyście obsłużyć każdą funkcję w projekcie, niezależnie od tego, jakie i ile argumentów przyjmuje.

## 3. Dekoratory: funkcje owijające w `FastAPI`, `PydanticAI` i `Langfuse`

W Go podobny efekt osiągasz przez jawne middleware (`func WithLogging(next Handler) Handler`). W Pythonie funkcje są obiektami pierwszej klasy (*first-class objects*): możesz przekazać funkcję jako argument innej funkcji i zwrócić nową funkcję jako wynik. Składnia `@dekorator` nad definicją funkcji nie jest żadną magią kompilatora — jest dosłownie lukrem składniowym dla jednego przypisania wykonanego w chwili definicji:

```python
# Zapis z dekoratorem:
@zmierz_czas(czasy)
def policz_sume(a: int, b: int) -> int:
    return a + b

# Jest 100% równoważny temu zapisowi:
def policz_sume(a: int, b: int) -> int:
    return a + b
policz_sume = zmierz_czas(czasy)(policz_sume)
```

W naszym przykładzie `zmierz_czas(rejestrowane_ms)` jest **fabryką dekoratorów** (dlatego ma trzy poziomy zagnieżdżenia: najpierw przyjmuje konfigurację `rejestrowane_ms`, zwraca `dekorator`, który przyjmuje docelową `funkcja` i zwraca `owijka`). Dokładnie tak samo działają w praktyce `@app.post("/chat")` w `FastAPI`, `@agent.tool` w `PydanticAI` oraz `@observe(name="rag_search")` w `Langfuse`.

Zwróć uwagę na dwa kluczowe detale produkcyjne w naszej implementacji `zmierz_czas`:
1. **Blok `try ... finally`:** zapisanie czasu wykonania w `finally` gwarantuje, że zmierzysz latencję również wtedy, gdy wywołanie API modelu rzuci wyjątek (np. timeout po 30 sekundach — to właśnie te nieudane żądania najbardziej chcesz widzieć w telemetrii!).
2. **`@functools.wraps(funkcja)`:** bez tej jednej linijki funkcja `policz_sume` po udekorowaniu traci swoją tożsamość — jej `__name__` zmienia się na `"owijka"`, a `__doc__` staje się `None`. W inżynierii AI to jest **krytyczna awaria**, bo frameworki takie jak `PydanticAI` czy serwer `MCP` automatycznie generują nazwę i opis narzędzia dla modelu LLM właśnie z `__name__`, `__doc__` oraz adnotacji parametrów funkcji! Jeśli zapomnisz o `@functools.wraps`, model LLM zamiast narzędzia `szukaj_w_rag` zobaczy bezimienne narzędzie `owijka` bez opisu i przestanie je wywoływać. Nasz test mutacyjny w sekcji 5 udowadnia to czarno na białym.

## 4. Nowoczesny system typów: `Protocol`, PEP 695 i `dataclass(slots=True)`

Jeśli cenisz w Go interfejsy spełniane niejawnie (*implicit interfaces* — „jeśli typ ma metodę `Read([]byte) (int, error)`, to jest `io.Reader`”), pokochasz **`typing.Protocol`** w Pythonie. Zamiast tworzyć sztywne drzewa dziedziczenia przez abstrakcyjne klasy bazowe (`ABC`), definiujesz kontrakt strukturalny:

```python
class KlientModelu(Protocol):
    def generuj(self, prompt: str) -> WynikLLM[str]: ...
```

Każda klasa — nasz adapter OpenAI, adapter Anthropic, klient Gemini albo lekki `LokalnyStubKlienta` w testach — spełnia `KlientModelu` automatycznie, o ile ma metodę `generuj(self, prompt: str) -> WynikLLM[str]`, bez dziedziczenia po żadnej klasie bazowej i bez importowania pliku z protokołem. Weryfikuje to statycznie `mypy --strict` przed uruchomieniem kodu. To jest nasz główny fundament czystej architektury w całym kursie (Faza 1 z mockami/lokalnymi backendami vs Faza 2 z chmurowymi SDK).

Obok `Protocol` używamy trzech konstrukcji typowania, które od Pythona 3.12 stały się niezwykle zwięzłe:
- **Typy generyczne PEP 695 (`class WynikLLM[T]:` oraz `def zmierz_czas[**P, R](...)`):** nie musisz już ręcznie deklarować obiektów `TypeVar("T")` ani `ParamSpec("P")` na górze pliku (co zresztą pilnuje reguła `UP046` w `ruff`). Parametr `**P` zachowuje w `mypy` dokładną sygnaturę argumentów udekorowanej funkcji — jeśli udekorujesz `policz_sume(a: int, b: int) -> int`, `mypy` nadal wykryje błąd, gdy wywołasz `policz_sume("2", 3)`!
- **`Literal["ok", "cached", "fallback"]` i `Annotated[int, "opis"]`:** `Literal` ogranicza zbiór dozwolonych wartości (jak zamknięty enum na poziomie typów), natomiast `Annotated` pozwala przyczepić do typu dowolne metadane odczytywane przez biblioteki w runtime (`FastAPI` używa go do zależności `Depends`, a `Pydantic v2` do reguł `Field(ge=0)` i dyskryminatorów unii).
- **`@dataclass(frozen=True, slots=True)`:** zwykły obiekt klasy w Pythonie przechowuje swoje atrybuty w dynamicznej tablicy haszującej `__dict__`, co zużywa ok. **152–200 bajtów** samego narzutu na jedną instancję. Opcja `slots=True` zastępuje `__dict__` stałą tablicą wskaźników o rozmiarze znanym z góry (analogicznie do pól `struct` w Go), obniżając rozmiar obiektu do ok. **56–72 bajtów** (oszczędność rzędu **60–65% RAM** przy milionach chunków lub rekordów ewaluacji) i przyspieszając odczyt atrybutów. Opcja `frozen=True` blokuje modyfikację pól po utworzeniu obiektu (`FrozenInstanceError`), chroniąc przed przypadkowymi efektami ubocznymi.

Kiedy **nie** używać `dataclass`? Kiedy dane przychodzą spoza zaufanego kodu (z HTTP, JSON-a od użytkownika lub odpowiedzi modelu LLM). `dataclass` nie waliduje typów w runtime ani nie parsuje JSON-a — do danych z granicy systemu służy `Pydantic v2`, który poznasz w następnej lekcji. `dataclass(frozen=True, slots=True)` stosuj do szybkich, wewnętrznych struktur domenowych tworzonych przez Twój własny, sprawdzony przez `mypy` kod.

## 5. Kompletny kod, pomiar pamięci i test mutacyjny

Poniżej znajdują się kompletne pliki z katalogu `code/02-generatory-typy/`.

```toml
# plik: 02-generatory-typy/pyproject.toml
[project]
name = "m01-generatory-typy"
version = "0.1.0"
description = "Moduł 1, Lekcja 2: generatory, dekoratory, Protocol, Generic i dataclass slots."
requires-python = ">=3.12"
dependencies = []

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
# plik: 02-generatory-typy/strumien_i_protokoly.py
"""Generatory (yield), dekoratory, Protocol (structural subtyping) i dataclass(slots=True)."""

from __future__ import annotations

import functools
import json
import time
import tracemalloc
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal, Protocol


@dataclass(frozen=True, slots=True)
class WynikLLM[T]:
    """Niemutowalny, kompaktowy kontener odpowiedzi z metadanymi zużycia."""

    model: str
    status: Literal["ok", "cached", "fallback"]
    dane: T
    tokeny: Annotated[int, "Łączna liczba tokenów zużytych w wywołaniu"]


class KlientModelu(Protocol):
    """Strukturalny kontrakt klienta LLM — odpowiednik interfejsu w Go.

    Każda klasa implementująca metodę `generuj(...)` spełnia ten protokół
    bez jawnego dziedziczenia.
    """

    def generuj(self, prompt: str) -> WynikLLM[str]: ...


def zmierz_czas[**P, R](
    rejestrowane_ms: list[float],
) -> Callable[[Callable[P, R]], Callable[P, R]]:
    """Dekorator mierzący czas wykonania funkcji z zachowaniem metadanych (`functools.wraps`)."""

    def dekorator(funkcja: Callable[P, R]) -> Callable[P, R]:
        @functools.wraps(funkcja)
        def owijka(*args: P.args, **kwargs: P.kwargs) -> R:
            start = time.perf_counter()
            try:
                return funkcja(*args, **kwargs)
            finally:
                rejestrowane_ms.append((time.perf_counter() - start) * 1000.0)

        return owijka

    return dekorator


def strumieniuj_jsonl(sciezka: Path) -> Iterator[dict[str, object]]:
    """Leniwy generator czytający duży plik JSONL linia po linii w stałej pamięci O(1)."""
    with sciezka.open("r", encoding="utf-8") as plik:
        for linia in plik:
            oczyszczona = linia.strip()
            if oczyszczona:
                obiekt = json.loads(oczyszczona)
                if isinstance(obiekt, dict):
                    yield obiekt


def wczytaj_caly_jsonl_do_listy(sciezka: Path) -> list[dict[str, object]]:
    """Zachłanne wczytanie całego pliku JSONL do listy w RAM (pamięć O(N))."""
    return list(strumieniuj_jsonl(sciezka))


def wykonaj_z_klientem(klient: KlientModelu, prompt: str) -> str:
    """Przyjmuje dowolny obiekt spełniający protokół `KlientModelu`."""
    wynik = klient.generuj(prompt)
    return f"[{wynik.status}:{wynik.model}] {wynik.dane}"


def porownaj_pamiec_generator_vs_lista(liczba_wierszy: int, tmp_plik: Path) -> tuple[int, int]:
    """Mierzy szczytowe zużycie RAM (w bajtach) przy liczeniu tokenów: generator vs lista."""
    with tmp_plik.open("w", encoding="utf-8") as f:
        for i in range(liczba_wierszy):
            rekord = {"id": i, "tokens": (i % 50) + 10, "text": "x" * 120}
            f.write(json.dumps(rekord) + "\n")

    tracemalloc.start()
    suma_gen = sum(int(str(r["tokens"])) for r in strumieniuj_jsonl(tmp_plik))
    _, szczyt_gen = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    tracemalloc.start()
    wszystkie = wczytaj_caly_jsonl_do_listy(tmp_plik)
    suma_list = sum(int(str(r["tokens"])) for r in wszystkie)
    _, szczyt_list = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    assert suma_gen == suma_list
    return szczyt_gen, szczyt_list


if __name__ == "__main__":
    import tempfile

    with tempfile.TemporaryDirectory() as katalog:
        plik = Path(katalog) / "dane.jsonl"
        gen_b, list_b = porownaj_pamiec_generator_vs_lista(20_000, plik)
        print(f"Szczyt RAM (generator, 20k wierszy): {gen_b / 1024:.1f} KiB")
        print(f"Szczyt RAM (lista,     20k wierszy): {list_b / 1024:.1f} KiB")
        print(f"Redukcja szczytowego RAM:            {list_b / max(gen_b, 1):.1f}x")
```

```python
# plik: 02-generatory-typy/test_strumien_i_protokoly.py
"""Testy generatorów, dekoratorów, strukturalnych protokołów i zużycia pamięci."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from strumien_i_protokoly import (
    WynikLLM,
    porownaj_pamiec_generator_vs_lista,
    wykonaj_z_klientem,
    zmierz_czas,
)


class LokalnyStubKlienta:
    """Nie dziedziczy po KlientModelu, ale spełnia jego Protocol strukturalnie."""

    def generuj(self, prompt: str) -> WynikLLM[str]:
        return WynikLLM(
            model="stub-v1",
            status="cached",
            dane=f"odpowiedź na: {prompt}",
            tokeny=42,
        )


def test_protocol_structural_subtyping() -> None:
    klient = LokalnyStubKlienta()
    assert wykonaj_z_klientem(klient, "ping") == "[cached:stub-v1] odpowiedź na: ping"


def test_dataclass_frozen_i_slots_chronia_przed_mutacja() -> None:
    wynik = WynikLLM(model="gpt-mini", status="ok", dane="ok", tokeny=10)
    assert not hasattr(wynik, "__dict__")
    with pytest.raises(FrozenInstanceError):
        wynik.tokeny = 99  # type: ignore[misc]


def test_dekorator_zachowuje_metadane_i_rejestruje_czas() -> None:
    czasy: list[float] = []

    @zmierz_czas(czasy)
    def policz_sume(a: int, b: int) -> int:
        """Dokumentacja testowa."""
        return a + b

    assert policz_sume(2, 3) == 5
    assert policz_sume.__name__ == "policz_sume"
    assert policz_sume.__doc__ == "Dokumentacja testowa."
    assert len(czasy) == 1
    assert czasy[0] >= 0.0


def test_generator_zuzywa_rzedy_wielkosci_mniej_ram_niz_lista(tmp_path: Path) -> None:
    szczyt_gen, szczyt_list = porownaj_pamiec_generator_vs_lista(5_000, tmp_path / "test.jsonl")
    assert szczyt_list > szczyt_gen * 20
```

Uruchomienie testów i benchmarku pamięciowego:

```bash
cd 01-python-podstawy-i-pydantic/code/02-generatory-typy
uv sync
uv run ruff check .
uv run mypy .
uv run pytest -v
uv run python strumien_i_protokoly.py
```

Prawdziwe wyjście pomiaru `tracemalloc`:

```text
Szczyt RAM (generator, 20k wierszy): 23.5 KiB
Szczyt RAM (lista,     20k wierszy): 10097.6 KiB
Redukcja szczytowego RAM:            429.8x
```

W ramach **testu mutacyjnego** zakomentowaliśmy pojedynczą linijkę `@functools.wraps(funkcja)` w dekoratorze `zmierz_czas`. Test `test_dekorator_zachowuje_metadane_i_rejestruje_czas` natychmiast padł:

```text
>       assert policz_sume.__name__ == "policz_sume"
E       AssertionError: assert 'owijka' == 'policz_sume'
```

To dokładnie ten sam mechanizm, przez który brak `@functools.wraps` we własnym dekoratorze logowania albo autoryzacji potrafi po cichu zniszczyć schematy OpenAPI w `FastAPI` lub nazwy narzędzi rejestrowanych w agencie LLM.

## Ćwiczenia

1. **Generator filtrujący w potoku (*generator pipeline*):** Dopisz funkcję `filtruj_duze_rekordy(strumien: Iterator[dict[str, object]], min_tokenow: int) -> Iterator[dict[str, object]]`, która przyjmuje generator z `strumieniuj_jsonl` i zwraca (`yield`) wyłącznie rekordy o `tokens >= min_tokenow`. Połącz oba generatory w łańcuch i wyjaśnij, ile pamięci RAM zajmuje taki dwustopniowy potok dla miliona rekordów.
2. **Dekorator z limitem ponowień (podwaliny pod Moduł 2):** Napisz własny dekorator `ponow_przy_bledzie(max_prob: int)` z `@functools.wraps`, który powtarza wywołanie funkcji maksymalnie `max_prob` razy, jeśli rzuci ona `RuntimeError`, a po wyczerpaniu prób przepuszcza ostatni wyjątek dalej. Przetestuj go w `pytest` na funkcji, która pada 2 razy i zwraca wynik przy 3. próbie.
3. **Decyzja architektoniczna (`Protocol` vs `ABC`):** Budujesz warstwę dostępu do 3 dostawców LLM (`OpenAI`, `Anthropic`, `Gemini`) i potrzebujesz lekkiego zamiennika do testów. Wyjaśnij w 3–4 zdaniach, dlaczego `Protocol` jest tu wygodniejszy niż abstrakcyjna klasa bazowa `ABC` — szczególnie wtedy, gdy jedna z klas pochodzi z zewnętrznej biblioteki.

<details>
<summary>Rozwiązania referencyjne</summary>

1. **Dwustopniowy potok generatorów:**
   ```python
   def filtruj_duze_rekordy(
       strumien: Iterator[dict[str, object]],
       min_tokenow: int,
   ) -> Iterator[dict[str, object]]:
       for rekord in strumien:
           if int(str(rekord.get("tokens", 0))) >= min_tokenow:
               yield rekord
   ```
   Taki potok nadal zużywa pamięć $O(1)$ (ok. 25 KiB niezależnie od miliona wierszy), ponieważ oba generatory przekazują sobie po jednym rekordzie naraz w trybie *pull* — żaden etap nie materializuje pośredniej listy.

2. **Dekorator `ponow_przy_bledzie`:**
   ```python
   def ponow_przy_bledzie[**P, R](max_prob: int) -> Callable[[Callable[P, R]], Callable[P, R]]:
       def dekorator(funkcja: Callable[P, R]) -> Callable[P, R]:
           @functools.wraps(funkcja)
           def owijka(*args: P.args, **kwargs: P.kwargs) -> R:
               for proba in range(1, max_prob + 1):
                   try:
                       return funkcja(*args, **kwargs)
                   except RuntimeError:
                       if proba == max_prob:
                           raise
               raise AssertionError("Nieosiągalne")
           return owijka
       return dekorator
   ```
   W teście użyj licznika `proby = 0` w funkcji z `nonlocal proby`: dla `proby < 3` rzucaj `RuntimeError("przejściowy błąd")`, przy 3. próbie zwróć `"ok"`. Przy `max_prob=3` wywołanie zwraca `"ok"`, przy `max_prob=2` propaguje `RuntimeError`.

3. **Dlaczego `Protocol` wygrywa z `ABC`:**
   - Z `Protocol` klient testowy ani klasa z zewnętrznego SDK nie muszą dziedziczyć po Twojej klasie bazowej — wystarczy, że mają metodę o wymaganej sygnaturze (dokładnie jak interfejsy w Go).
   - Unikasz wiązania zależności w dwie strony (moduł niskiego poziomu nie musi importować klasy bazowej z warstwy domenowej), a `mypy --strict` wciąż gwarantuje pełne bezpieczeństwo typów w czasie analizy statycznej.

</details>

## Ściągawka

| Konstrukcja | Mechanizm pod spodem | Główny przypadek użycia w AI | Koszt / pułapka |
| :--- | :--- | :--- | :--- |
| `yield` (generator) | Zamrożona ramka stosu, pamięć $O(1)$ | Streaming tokenów, duże pliki JSONL | Jednorazowy przebieg — druga pętla jest pusta |
| `*args` / `**kwargs` | Pakowanie/rozpakowywanie `tuple` i `dict` | Owijki, adaptery SDK, middleware | Wymuszaj parametry nazwane przez `*` w API |
| `@dekorator` + `@wraps` | Funkcja wyższego rzędu kopiująca metadane | `@app.post`, `@agent.tool`, `@observe` | Bez `@functools.wraps` giną `__name__` i `__doc__` |
| `Protocol` | *Structural subtyping* sprawdzane przez `mypy` | Interfejsy dostawców LLM, baz RAG i cache | Zero narzutu w runtime (tylko analiza statyczna) |
| `@dataclass(frozen=True, slots=True)` | Brak `__dict__`, niemutowalne pola | Wewnętrzne rekordy tokenów, chunków, metryk | Nie waliduje JSON-a z zewnątrz — od tego jest Pydantic |

## Podsumowanie

1. Generatory (`yield`) przetwarzają dane element po elemencie bez budowania pośrednich list — w naszym pomiarze dla 20 000 wierszy JSONL zmniejszyły szczytowe zużycie RAM **429,8-krotnie** (23,5 KiB wobec 10 MiB).
2. Dekoratory to zwykłe funkcje wyższego rzędu owijające inne funkcje; w ekosystemie AI zawsze łącz je z `@functools.wraps`, bo frameworki budują schematy API i definicje narzędzi z `__name__` i `__doc__`.
3. `Protocol` przenosi do Pythona najmocniejszą zaletę interfejsów Go (brak wymuszonego dziedziczenia), a w połączeniu z PEP 695 (`class WynikLLM[T]`, `**P`) i `@dataclass(frozen=True, slots=True)` daje szybki, zwarty i w pełni typowany kod domenowy.

---

**Poprzednia lekcja:** [1. Model pamięci CPythona, referencje, mutowalność i protokół `with`](01-model-pamieci-mutowalnosc-i-zasoby.md) · **Następna lekcja:** [3. `Pydantic v2` pod spodem (Rust, dyskryminowane unie, JSON Schema) i `pytest`](03-pydantic-v2-i-pytest.md) · [Spis treści modułu](README.md) · [Spis treści serii](../README.md)
