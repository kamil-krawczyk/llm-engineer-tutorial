---
id: llm-eng-01-01
title: Model pamięci CPythona, referencje, mutowalność i protokół with
difficulty: Podstawowy
section: Część I — Wbudowany kurs: Produkcyjny Python dla AI / LLM Engineera
prerequisites:
  - ../00-srodowisko-i-narzedzia/02-konfiguracja-sekrety-i-docker.md
---

# 1. Model pamięci CPythona, referencje, mutowalność i protokół `with`

## Informacje o module

- **Poziom trudności:** Podstawowy (dla programisty znającego Go / Dart).
- **Wymagania wstępne:** [Moduł 0](../00-srodowisko-i-narzedzia/README.md) oraz ogólne doświadczenie programistyczne (zmienne, stos vs sterta, struktury, pliki). Nie musisz znać Pythona — budujemy model mentalny od fundamentu CPythona.
- **Cele nauki:** Po tej lekcji potrafisz:
  1. Wyjaśnić, dlaczego każda zmienna w Pythonie jest referencją (etykietą) do obiektu `PyObject` na stercie, oraz czym różni się przypisanie w Pythonie od kopiowania struktury przez wartość w Go.
  2. Rozpoznać i wyeliminować dwa najgroźniejsze błędy wycieku stanu w aplikacjach LLM: mutowalny argument domyślny (`def f(x=[])`) oraz płytkie kopiowanie listy słowników wiadomości.
  3. Zastosować idiomatyczne *list comprehensions*, `pathlib.Path` oraz własny *context manager* (`with`, `__enter__`/`__exit__` z poprawnym typem `Literal[False]`) jako odpowiednik `defer` z Go.
  4. Zbudować czytelny łańcuch wyjątków domenowych (`raise ... from err`), który nie gubi pierwotnej przyczyny awarii w logach produkcyjnych.

---

Najpoważniejsze błędy, jakie programiści Go i Darta popełniają w pierwszych tygodniach pisania w Pythonie, nie wynikają z braku znajomości składni — składnię opanujesz w jeden wieczór. Wynikają z **fałszywego przenoszenia modelu pamięci**. W Go przypisanie `b := a` dla struktury kopiuje bajty wartości, a przekazywanie wskaźnika jest jawne (`*Session`). W Pythonie **wszystko jest obiektem na stercie, a każda zmienna jest referencją (wskaźnikiem) na ten obiekt**. Jeśli nie widzisz tej mechaniki w głowie, potrafisz przypadkiem zmodyfikować historię rozmowy jednego klienta firmy, edytując listę wiadomości drugiego klienta, albo zamienić argument domyślny funkcji w globalny, współdzielony bufor, w którym wyciekają prywatne prompty między żądaniami HTTP.

W tej lekcji rozbierzemy model obiektowy CPythona do poziomu struktur w pamięci, porównamy typy mutowalne i niemutowalne, pokażemy konkretny scenariusz wycieku kontekstu w czacie LLM i naprawimy go głębokim kopiowaniem. Następnie zastąpimy znane Ci z Go wzorce obsługi zasobów i błędów (`defer`, zwracane `error`) ich produkcyjnymi odpowiednikami w Pythonie: protokołem `with` oraz łańcuchem wyjątków `raise ... from err`.

## 1. Zmienna jako etykieta na obiekt i pułapki mutowalności

W CPythonie (standardowym interpreterze Pythona napisanym w C) nawet zwykła liczba całkowita `42` albo napis `"user"` nie leży jako gołe 8 bajtów na stosie funkcji. Każdy byt jest alokowany na stercie jako struktura C `PyObject`, posiadająca nagłówek z licznikiem referencji (`ob_refcnt` — podstawa zarządzania pamięcią obok detektora cykli GC) oraz wskaźnikiem na typ (`ob_type`). Nazwa zmiennej w lokalnej przestrzeni nazw funkcji to jedynie **etykieta przyczepiona do wskaźnika na konkretny `PyObject`**.

Dlatego operator przypisania `b = a` w Pythonie **nigdy nie kopiuje danych**. Tworzy wyłącznie drugą etykietę wskazującą na ten sam adres w pamięci (który możesz sprawdzić funkcją `id(a) == id(b)` lub operatorem tożsamości `a is b`) i zwiększa `ob_refcnt` o jeden. Ta operacja kosztuje zawsze czas $O(1)$ i zero alokacji bajtów, niezależnie od tego, czy `a` jest liczbą całkowitą, czy listą 100 000 dokumentów RAG.

Dopiero to rozróżnienie pozwala zrozumieć podział typów Pythona na dwie rodziny:
- **Obiekty niemutowalne (*immutable*):** `int`, `float`, `bool`, `str`, `bytes`, `tuple`, `frozenset`. Raz utworzony obiekt w pamięci nigdy nie zmienia swojej zawartości. Gdy piszesz `s = s + "!"`, CPython alokuje **nowy** obiekt `str` i przepina etykietę `s` na nowy adres; inne etykiety wskazujące na stary napis widzą nadal niezmienioną wartość.
- **Obiekty mutowalne (*mutable*):** `list`, `dict`, `set`, większość klas użytkownika. Operacje takie jak `lista.append(x)` lub `slownik["role"] = "user"` modyfikują pamięć **w miejscu** (*in-place*) pod istniejącym adresem. Każda inna etykieta wskazująca na ten sam obiekt natychmiast widzi tę zmianę.

```mermaid
flowchart LR
    subgraph "Płytka kopia list(historia)"
        A["sesja_a (lista #1)"] --> D1["dict {'role':'user', 'content':'Firma A'}"]
        B["sesja_a2 (lista #2)"] --> D1
        B --> D2["dict {'role':'user', 'content':'Drugie pytanie'}"]
    end
```

Spójrz na diagram powyżej — dokładnie tak wygląda **pułapka płytkiej kopii** (*shallow copy*), która regularnie doprowadza do wycieków lub korupcji historii czatu w aplikacjach LLM. Gdy masz historię rozmowy jako `list[dict[str, str]]` i robisz kopię listy przez `nowa = list(historia)` albo `historia.copy()`, Python alokuje **nowy obiekt listy**, ale w środku umieszcza **te same referencje do starych słowników wiadomości**. Jeśli później fragment kodu normalizujący lub redagujący PII zmieni w kopii `nowa[0]["content"] = "[ZREDAKOWANO]"`, to po cichu nadpisze również oryginalną listę `historia[0]["content"]` przechowywaną w pamięci sesji lub cache!

Jeszcze groźniejsza jest klasyczna pułapka Pythona: **mutowalny argument domyślny**. Wyobraź sobie funkcję napisaną w pośpiechu:

```python
# ANTWWZORZEC — NIE PISZ TAK!
def dodaj_zle(tresc: str, historia: list[dict[str, str]] = []) -> list[dict[str, str]]:
    historia.append({"role": "user", "content": tresc})
    return historia
```

Dlaczego to jest katastrofa bezpieczeństwa na produkcji? W Pythonie instrukcja `def` jest wykonywana **raz**, w momencie importu modułu, a nie przy każdym wywołaniu funkcji. Wyrażenie `[]` tworzy dokładnie **jedną** listę na stercie i przypina ją na stałe do atrybutu `dodaj_zle.__defaults__`. Gdy użytkownik A wywołuje `dodaj_zle("Moje hasło to 123")`, jego wiadomość trafia do tej jednej wspólnej listy. Minutę później użytkownik B wywołuje `dodaj_zle("Jakie mam saldo?")` bez podania parametru `historia` — i w odpowiedzi dostaje listę zawierającą tajną wiadomość użytkownika A! Dlatego w Pythonie jedynym bezpiecznym wzorcem jest **wartość domyślna `None`** (`historia: list[dict[str, str]] | None = None`) i tworzenie świeżej listy wewnątrz ciała funkcji. Co więcej, nasz linter `ruff` z włączoną grupą reguł `B` (*flake8-bugbear*, reguła `B006`) automatycznie odrzuci `def f(x=[])` jeszcze przed commitem.

Ile kosztuje `copy.deepcopy` i kiedy **nie** warto go używać? Dla typowej historii czatu (20 wiadomości po ~300 znaków, łącznie ~6 KB tekstu) `copy.deepcopy` w Pythonie 3.12 wykonuje się w około **20–40 mikrosekund** — całkowicie pomijalny ułamek względem 800 ms latencji API modelu LLM. Natomiast jeśli przetwarzasz tablicę 50 000 wektorów embeddingów albo gigabajtowy obiekt `numpy.ndarray`, `copy.deepcopy` po liście słowników byłoby bardzo kosztowne w czasie i RAM-ie: tam zamiast głębokiego kopiowania używasz typów niemutowalnych (`tuple`, `@dataclass(frozen=True)`) albo widoków `numpy` bez kopiowania bufora.

## 2. Bezpieczne operacje na historii rozmów i *comprehensions*

Zobaczmy, jak te zasady przekładają się na czysty, idiomatyczny kod w `code/01-model-pamieci/sesja_czatu.py`. Oprócz bezpiecznej funkcji `dodaj_wiadomosc_bezpiecznie` (z `None` jako wartością domyślną i `copy.deepcopy`) mamy tam funkcję `filtruj_wiadomosci_uzytkownika` napisaną jako **wyrażenie listowe** (*list comprehension*).

Dla programisty Go *list comprehension* może początkowo wyglądać jak syntaktyczny skrót, ale pod spodem jest czymś więcej: w bajtkodzie CPythona pętla wewnątrz `[wyrazenie for element in zrodlo if warunek]` używa dedykowanej instrukcji `LIST_APPEND` bez każdorazowego wyszukiwania metody `.append` w słowniku atrybutów obiektu listy. W rezultacie dla typowych transformacji na listach *comprehension* jest zarówno krótsze, jak i o ok. 20–35% szybsze od klasycznej pętli `for` z `wynik.append(...)`. Warto jednak zachować umiar: jeśli wyrażenie wymaga więcej niż jednej prostej pętli `for` i jednego warunku `if`, rozbij je na jawną funkcję lub zwykłą pętlę — czytelność dla zespołu zawsze wygrywa z jednolinijkową akrobatyką.

## 3. Protokół `with`, `pathlib.Path` i łańcuchy wyjątków

W Go deterministyczne zwalnianie zasobów (plików, połączeń TCP, blokad muteksowych) załatwiasz instrukcją `defer f.Close()` tuż po otwarciu zasobu. W Pythonie nie polegasz na Garbage Collectorze przy zamykaniu plików ani gniazd sieciowych — szczególnie w długowiecznych serwerach `FastAPI`, gdzie opóźnione zamknięcie deskryptorów kończy się błędem systemu operacyjnego `OSError: [Errno 24] Too many open files`. Zamiast `defer` Python udostępnia **menedżer kontekstu** (ang. *context manager*) uruchamiany instrukcją `with`.

Jak działa `with dziennik as d:` pod spodem? Interpreter zamienia blok `with` w deterministyczny mechanizm gwarantowanego sprzątania:
1. Wywołuje metodę `dziennik.__enter__()` i przypisuje jej wynik do zmiennej `d`.
2. Wykonuje ciało bloku `with`.
3. **Zawsze** przy opuszczaniu bloku — zarówno przy normalnym zakończeniu, jak i przy `return`, `break` albo rzuceniu wyjątku — wywołuje `dziennik.__exit__(exc_type, exc_val, exc_tb)`.
4. Jeśli `__exit__` zwróci `False` (lub `None`), ewentualny wyjątek leci dalej w górę stosu. Jeśli zwróciłoby `True`, wyjątek zostałby po cichu stłumiony — czego prawie nigdy nie chcesz robić.

Zwróć uwagę na niezwykle ciekawy detal, który podczas weryfikacji tej lekcji wyłapał nasz `mypy 2.5.0 --strict`! Gdy początkowo oznaczyliśmy zwracany typ `__exit__` jako `-> bool`, `mypy` odrzucił kod błędem `[exit-return]`: jeśli sygnatura mówi `bool`, analizator statyczny musi założyć, że metoda *może* zwrócić `True` i połknąć wyjątek, co uniemożliwia mu poprawne wnioskowanie o przepływie sterowania po bloku `with`. Poprawna sygnatura w nowoczesnym Pythonie to **`-> Literal[False]`** (lub `-> None`), co daje kompilatorowi typów twardą gwarancję, że wyjątek nigdy nie zniknie w ciemności.

Drugi idiom w naszym kodzie to **`pathlib.Path`** zamiast przestarzałego klejenia ścieżek napisami (`os.path.join`). Obiekt `Path` przeciąża operator `/` (`katalog / "logi" / "sesja.jsonl"`), działa identycznie na macOS, Linuksie i Windowsie oraz oferuje czytelne metody `sciezka.parent.mkdir(parents=True, exist_ok=True)` czy `sciezka.open("a", encoding="utf-8")`. Zawsze podawaj jawnie `encoding="utf-8"` przy otwieraniu plików tekstowych — domyślne kodowanie systemu operacyjnego bywa różne w kontenerach minimalnych i na Windowsie, co natychmiast psuje polskie znaki diakrytyczne.

Trzeci filar to obsługa błędów. W Go zwracasz parę `(wynik, err)` i owijasz kontekst przez `fmt.Errorf("...: %w", err)`. W Pythonie błędy propagują się wyjątkami `try / except`, a dokładnym odpowiednikiem `%w` jest konstrukcja **`raise BladDomenowy("kontekst") from err`**. Dlaczego samo `raise BladDomenowy(...)` bez `from err` jest słabsze? Ponieważ `from err` zapisuje oryginalny wyjątek w atrybucie `__cause__` i drukuje pełny łańcuch przyczynowy w tracebacku. W logach produkcyjnych od razu widzisz jednocześnie *co zawiodło biznesowo* (`Uszkodzony JSON w pliku zepsuty.jsonl, linia 2`) oraz *jaki dokładnie błąd techniczny rzucił parser* (`JSONDecodeError: Expecting property name enclosed in double quotes`).

> **Pułapka:** Nigdy nie pisz w Pythonie gołego `except:` ani `except Exception: pass`. Pierwsza forma przechwytuje nawet `KeyboardInterrupt` (Ctrl+C) i `SystemExit`, uniemożliwiając normalne zatrzymanie serwera; druga zamienia realną awarię w ciche zniknięcie danych. Łap zawsze konkretny typ błędu (np. `json.JSONDecodeError`, `httpx.TimeoutException`) i albo go napraw, albo owiń w wyjątek domenowy przez `raise ... from err`.

## 4. Kompletny kod, weryfikacja i test mutacyjny

Poniżej znajduje się cały moduł z katalogu `code/01-model-pamieci/` (konfiguracja `pyproject.toml`, implementacja `sesja_czatu.py` i testy `test_sesja_czatu.py`).

```toml
# plik: 01-model-pamieci/pyproject.toml
[project]
name = "m01-model-pamieci"
version = "0.1.0"
description = "Moduł 1, Lekcja 1: model pamięci, mutowalność, context managery i wyjątki."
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
# plik: 01-model-pamieci/sesja_czatu.py
"""Demonstracja modelu referencji, kopiowania, context managera i łańcucha wyjątków."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from types import TracebackType
from typing import Literal, TextIO


class BladHistoriiCzatu(RuntimeError):
    """Domenowy błąd operacji na historii konwersacji LLM."""


def dodaj_wiadomosc_bezpiecznie(
    tresc: str,
    rola: str = "user",
    historia: list[dict[str, str]] | None = None,
) -> list[dict[str, str]]:
    """Zwraca nową listę z dopisaną wiadomością bez mutowania argumentu wejściowego.

    Celowo używa `historia: list[...] | None = None` zamiast mutowalnego domyślnego `[]`
    oraz głębokiej kopii słowników wiadomości, aby uniknąć wycieku kontekstu między sesjami.
    """
    bazowa = copy.deepcopy(historia) if historia is not None else []
    bazowa.append({"role": rola, "content": tresc})
    return bazowa


def filtruj_wiadomosci_uzytkownika(
    historia: list[dict[str, str]],
    min_znakow: int = 1,
) -> list[str]:
    """Wyciąga niepuste treści wiadomości użytkownika za pomocą list comprehension."""
    return [
        w["content"].strip()
        for w in historia
        if w.get("role") == "user" and len(w.get("content", "").strip()) >= min_znakow
    ]


class DziennikSesjiLLM:
    """Context manager zapisujący transkrypcję sesji do pliku JSONL.

    Odpowiednik wzorca `defer f.Close()` z Go: metoda `__exit__` wykona się zawsze,
    nawet jeśli w bloku `with` zostanie rzucony wyjątek.
    """

    def __init__(self, sciezka: Path) -> None:
        self.sciezka = sciezka
        self._plik: TextIO | None = None
        self.zamkniety: bool = False
        self.liczba_zapisow: int = 0

    def __enter__(self) -> DziennikSesjiLLM:
        self.sciezka.parent.mkdir(parents=True, exist_ok=True)
        self._plik = self.sciezka.open("a", encoding="utf-8")
        self.zamkniety = False
        return self

    def zapisz(self, rekord: dict[str, object]) -> None:
        if self.zamkniety or self._plik is None:
            raise BladHistoriiCzatu("Próba zapisu do zamkniętego dziennika sesji.")
        self._plik.write(json.dumps(rekord, ensure_ascii=False) + "\n")
        self._plik.flush()
        self.liczba_zapisow += 1

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> Literal[False]:
        if self._plik is not None:
            self._plik.close()
        self.zamkniety = True
        # Zwrócenie False oznacza: NIE tłum wyjątku, pozwól mu propagować dalej.
        return False


def wczytaj_historie_jsonl(sciezka: Path) -> list[dict[str, object]]:
    """Wczytuje historię JSONL z czytelnym łańcuchem wyjątków (`raise ... from err`)."""
    if not sciezka.exists():
        raise BladHistoriiCzatu(f"Brak pliku historii: {sciezka}")

    wynik: list[dict[str, object]] = []
    with sciezka.open("r", encoding="utf-8") as plik:
        for nr_linii, linia in enumerate(plik, start=1):
            oczyszczona = linia.strip()
            if not oczyszczona:
                continue
            try:
                obiekt = json.loads(oczyszczona)
            except json.JSONDecodeError as err:
                raise BladHistoriiCzatu(
                    f"Uszkodzony JSON w pliku {sciezka.name}, linia {nr_linii}."
                ) from err
            if not isinstance(obiekt, dict):
                typ_nazwy = type(obiekt).__name__
                raise BladHistoriiCzatu(
                    f"Oczekiwano obiektu JSON w linii {nr_linii}, otrzymano {typ_nazwy}."
                )
            wynik.append(obiekt)
    return wynik
```

```python
# plik: 01-model-pamieci/test_sesja_czatu.py
"""Testy izolacji referencji, context managera i łańcucha wyjątków."""

from __future__ import annotations

from pathlib import Path

import pytest

from sesja_czatu import (
    BladHistoriiCzatu,
    DziennikSesjiLLM,
    dodaj_wiadomosc_bezpiecznie,
    filtruj_wiadomosci_uzytkownika,
    wczytaj_historie_jsonl,
)


def test_brak_wycieku_miedzy_sesjami_i_brak_mutacji_wejscia() -> None:
    sesja_a = dodaj_wiadomosc_bezpiecznie("Cześć z firmy A")
    sesja_b = dodaj_wiadomosc_bezpiecznie("Tajne pytanie firmy B")

    assert len(sesja_a) == 1
    assert len(sesja_b) == 1
    assert sesja_a is not sesja_b

    # Głęboka kopia chroni również słowniki wewnątrz listy
    sesja_a2 = dodaj_wiadomosc_bezpiecznie("Drugie pytanie", historia=sesja_a)
    sesja_a2[0]["content"] = "ZMODYFIKOWANO"
    assert sesja_a[0]["content"] == "Cześć z firmy A"


def test_filtruj_wiadomosci_uzytkownika() -> None:
    historia = [
        {"role": "system", "content": "Jesteś asystentem."},
        {"role": "user", "content": "  Ile kosztuje GPT?  "},
        {"role": "assistant", "content": "Zależy od modelu."},
        {"role": "user", "content": "   "},
    ]
    assert filtruj_wiadomosci_uzytkownika(historia) == ["Ile kosztuje GPT?"]


def test_context_manager_zamyka_plik_nawet_przy_wyjatku(tmp_path: Path) -> None:
    sciezka = tmp_path / "logi" / "sesja.jsonl"
    dziennik = DziennikSesjiLLM(sciezka)

    with pytest.raises(ValueError, match="Symulowana awaria API"), dziennik as d:
        d.zapisz({"role": "user", "content": "Pierwszy krok"})
        raise ValueError("Symulowana awaria API")

    assert dziennik.zamkniety is True
    assert dziennik.liczba_zapisow == 1
    rekordy = wczytaj_historie_jsonl(sciezka)
    assert rekordy == [{"role": "user", "content": "Pierwszy krok"}]


def test_uszkodzony_jsonl_zachowuje_lancuch_wyjatkow(tmp_path: Path) -> None:
    sciezka = tmp_path / "zepsuty.jsonl"
    sciezka.write_text('{"role": "user"}\n{to nie jest json\n', encoding="utf-8")

    with pytest.raises(BladHistoriiCzatu, match="linia 2") as exc_info:
        wczytaj_historie_jsonl(sciezka)

    assert exc_info.value.__cause__ is not None
    assert type(exc_info.value.__cause__).__name__ == "JSONDecodeError"
```

Uruchomienie weryfikacji w katalogu `01-python-podstawy-i-pydantic/code/01-model-pamieci`:

```bash
cd 01-python-podstawy-i-pydantic/code/01-model-pamieci
uv sync
uv run ruff check .
uv run mypy .
uv run pytest -v
```

Wszystkie 4 testy przeszły w `0.01s`, a `ruff` i `mypy --strict` potwierdziły zero błędów. Aby udowodnić na żywo zagrożenie płytkiego kopiowania, wykonaliśmy **test mutacyjny**: zamieniliśmy `copy.deepcopy(historia)` na płytkie `list(historia)`. Natychmiast po uruchomieniu `uv run pytest -q` test `test_brak_wycieku_miedzy_sesjami_i_brak_mutacji_wejscia` wyleciał z błędem:

```text
>       assert sesja_a[0]["content"] == "Cześć z firmy A"
E       AssertionError: assert 'ZMODYFIKOWANO' == 'Cześć z firmy A'
```

Zmiana w `sesja_a2[0]` przeszła przez wspólną referencję słownika i zniszczyła oryginał w `sesja_a`. Po przywróceniu `copy.deepcopy` testy wróciły na zielono (szczegóły w [dzienniku weryfikacji](weryfikacja/01-model-pamieci-mutowalnosc-i-zasoby.md)).

## Ćwiczenia

1. **Zepsuj i napraw argument domyślny:** W kopii `sesja_czatu.py` zmień sygnaturę `dodaj_wiadomosc_bezpiecznie` tak, by domyślna wartość wynosiła `historia: list[dict[str, str]] = []` i usuń `copy.deepcopy`. Uruchom kolejno `uv run ruff check .` oraz `uv run pytest -v`. Zobacz, którą dokładnie regułę zgłosi `ruff` i jak zachowa się `test_brak_wycieku_miedzy_sesjami_i_brak_mutacji_wejscia`. Następnie cofnij zmianę.
2. **Słownikowe comprehension (*dict comprehension*):** Napisz funkcję `policz_wiadomosci_na_role(historia: list[dict[str, str]]) -> dict[str, int]`, która zwraca liczbę wiadomości dla każdej roli (`system`, `user`, `assistant`). Rozwiąż to czytelnie z użyciem `collections.Counter` albo pętli, a potem porównaj z *dict comprehension* i oceń złożoność obliczeniową ($O(N)$ vs $O(N^2)$ przy naiwnym `.count()`).
3. **Kontekst w Go vs Python:** Dlaczego w `DziennikSesjiLLM.__exit__` sprawdzamy `if self._plik is not None:` przed wywołaniem `.close()`, skoro `__enter__` zawsze otwiera plik? Podaj konkretny przypadek, w którym bez tego warunku `mypy --strict` nie przepuści kodu, i drugi przypadek, w którym brak `self._plik` może wystąpić w runtime.

<details>
<summary>Rozwiązania referencyjne</summary>

1. **Reguła `ruff` i zachowanie testu:**
   - `ruff check .` natychmiast zgłasza błąd **`B006 Do not use mutable data structures for argument defaults`** (*flake8-bugbear*).
   - `pytest` pada na `assert len(sesja_a) == 1` albo `assert len(sesja_b) == 1` (ponieważ `sesja_a` i `sesja_b` wskazują na ten sam obiekt listy długości 2, więc `sesja_a is sesja_b` staje się `True`!).

2. **Zliczanie ról bez pułapki $O(N^2)$:**
   - Naiwne `{r: sum(1 for w in historia if w["role"] == r) for r in {w["role"] for w in historia}}` przechodzi listę tyle razy, ile jest unikalnych ról (przy wielu kluczach rośnie do $`O(N \cdot K)`$).
   - Jednoprzebiegowe, czyste rozwiązanie $O(N)$ to `dict(Counter(w["role"] for w in historia if "role" in w))` z `from collections import Counter`.

3. **Dlaczego sprawdzamy `self._plik is not None`:**
   - Dla `mypy --strict` typ atrybutu z `__init__` to `TextIO | None`. Statyczny analizator nie zakłada, że `__exit__` zostanie wywołane wyłącznie po pomyślnym `__enter__`, więc wymaga zawężenia typu (*type narrowing*) przed wywołaniem `.close()`.
   - W runtime ktoś może ręcznie wywołać metodę lub przechwycić sytuację, w której `__enter__` zostało przerwane przed przypisaniem `self._plik` — jawna obsługa chroni przed nieczytelnym `AttributeError: 'NoneType' object has no attribute 'close'`.

</details>

## Ściągawka

| Koncepcja z Go / Dart | Odpowiednik w Pythonie 3.12 | Kluczowa różnica / pułapka |
| :--- | :--- | :--- |
| Przypisanie struktury (kopia wartości) | `b = a` (kopia referencji na `PyObject`) | Dla `list`/`dict` mutacja przez `b` zmienia też `a` |
| Brak odpowiednika w Go | `def f(x=[])` (antywzorzec!) | Lista domyślna powstaje raz przy `def` — zawsze używaj `None` |
| Kopia głęboka | `copy.deepcopy(x)` vs `list(x)` | `list(x)` kopiuje tylko zewnętrzną listę, współdzieląc słowniki w środku |
| `defer f.Close()` | `with zasob as f:` (`__enter__`/`__exit__`) | Zwracaj `Literal[False]` z `__exit__`, żeby nie tłumić wyjątków |
| `filepath.Join(...)` | `Path("a") / "b.jsonl"` | Zawsze podawaj `encoding="utf-8"` przy otwieraniu plików |
| `fmt.Errorf("...: %w", err)` | `raise MojBlad("...") from err` | Zachowuje pierwotny wyjątek w `__cause__` i pełnym tracebacku |

## Podsumowanie

1. Każda zmienna w Pythonie jest etykietą wskazującą na obiekt `PyObject` na stercie; przypisanie nigdy nie kopiuje danych, lecz zwiększa licznik referencji.
2. Mutowalne argumenty domyślne (`def f(x=[])`) i płytkie kopie struktur zagnieżdżonych (`list(historia)`) to bezpośrednie źródła wycieku kontekstu między sesjami w aplikacjach AI — chroni przed nimi wzorzec `None` + `copy.deepcopy` oraz reguła `B006` w `ruff`.
3. Deterministyczne zamykanie zasobów w Pythonie realizuje protokół `with` (`__enter__` / `__exit__ -> Literal[False]`), a czytelne śledzenie awarii w produkcji zapewnia łańcuch wyjątków `raise ... from err`.

---

**Poprzednia lekcja:** [Moduł 0, Lekcja 2: Konfiguracja, sekrety (`pydantic-settings`) i infrastruktura lokalna (`docker-compose`)](../00-srodowisko-i-narzedzia/02-konfiguracja-sekrety-i-docker.md) · **Następna lekcja:** [2. Generatory (`yield`), dekoratory i system typów (`Protocol`, PEP 695, `slots`)](02-generatory-dekoratory-i-system-typow.md) · [Spis treści modułu](README.md) · [Spis treści serii](../README.md)
