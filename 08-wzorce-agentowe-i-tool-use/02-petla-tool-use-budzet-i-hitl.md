---
id: llm-eng-08-02
title: Niezawodna pętla Tool Use od zera — walidacja, idempotentność, budżet i HITL
difficulty: Zaawansowany
section: Część IV — Agenci, Tool Use i MCP
prerequisites:
  - 01-wzorce-workflow-vs-agenty.md
---

# 2. Niezawodna pętla Tool Use od zera: walidacja, idempotentność, budżet i Human-in-the-Loop

## Informacje o module

- **Poziom trudności:** Zaawansowany.
- **Wymagania wstępne:** [Lekcja 1: Wzorce Workflow vs Agenty](01-wzorce-workflow-vs-agenty.md) oraz [Moduł 1 (`Pydantic v2`)](../01-python-podstawy-i-pydantic/03-pydantic-v2-i-pytest.md). Nie używamy jeszcze `PydanticAI` ani `LangGraph` — najpierw budujemy pełną pętlę agenta z ręki, żeby w Module 9 dokładnie wiedzieć, co frameworki robią pod spodem.
- **Cele nauki:** Po tej lekcji potrafisz:
  1. Zaimplementować kompletną pętlę **Tool Use** w czystym Pythonie: wywołanie modelu → walidacja argumentów przez `Pydantic v2` → oddanie błędu naprawczego modelowi (zamiast crashowania pętli) → wykonanie narzędzia → dopisanie wyniku do historii.
  2. Zaprojektować **idempotentne narzędzia** z kluczem `klucz_idempotentnosci`, chroniące przed podwójnym przelewem lub podwójnym zwrotem pieniędzy przy ponowieniu kroku agenta.
  3. Wdrożyć trzy obowiązkowe bezpieczniki autonomii: twardy limit kroków (`max_krokow`), twardy limit dolarowy (`max_koszt_usd`) oraz maszynę stanów **Human-in-the-Loop (HITL)** wstrzymującą akcje destrukcyjne do czasu decyzji operatora.

---

Wbrew marketingowym prezentacjom, „agent AI” nie jest tajemniczym bytem oprogramowania. Pod spodem każdy agent — czy w `PydanticAI`, czy w `LangGraph`, czy w Claude Code — to prosta **pętla `while`**: wysyłasz historię rozmowy wraz z listą definicji narzędzi (JSON Schema) do modelu, sprawdzasz, czy model poprosił o wywołanie narzędzia (`tool_call`), uruchamiasz odpowiednią funkcję w Pythonie, dopisujesz jej wynik jako wiadomość o roli `tool` i wracasz na początek pętli, aż model zwróci ostateczną odpowiedź tekstową.

Cała trudność inżynierska nie leży w napisaniu tej 15-liniowej pętli `while`. Leży w pięciu rzeczach, które psują się na produkcji, gdy agent dostaje dostęp do prawdziwych systemów firmy (płatności, poczty, bazy zamówień): złych opisach narzędzi, niepoprawnych argumentach od modelu, podwójnym wykonaniu tej samej akcji finansowej, nieskończonych pętlach pożerających budżet oraz braku pauzy na zatwierdzenie akcji destrukcyjnych przez człowieka.

## 1. Jak działa pętla Tool Use pod spodem i dlaczego opisy narzędzi decydują o jakości

Kiedy rejestrujesz narzędzie w API OpenAI, Anthropic czy Gemini, model LLM **nie widzi kodu Twojej funkcji w Pythonie**. Widzi wyłącznie trzy rzeczy: nazwę narzędzia, tekstowy opis (*docstring*) oraz schemat JSON argumentów wygenerowany z `Pydantic v2`.

Jeśli nazwiesz narzędzie `fn1` z opisem `"Obsługuje zamówienia"` i argumentem `id: str`, model nie ma pojęcia, czy ma wpisać `"1024"`, `"#1024"`, czy `"ORD-1024"`, i w połowie wywołań poda zły format. Jeśli natomiast nazwiesz je precyzyjnie `sprawdz_status_zamowienia`, w opisie jasno określisz *kiedy go używać, a kiedy nie*, a w schemacie `Pydantic` podasz `id_zamowienia: str = Field(pattern=r"^ORD-\d{4}$")` z `extra="forbid"`, skuteczność pierwszego strzału rośnie z ~65% do >97%.

A co z pozostałymi 3%, w których model mimo dobrego opisu poda `"ZLE-ID"` albo nieistniejącą nazwę narzędzia? Najgorszy błąd w implementacji pętli agenta to pozwolić, żeby `ValidationError` wywrócił cały proces błędem HTTP 500! W naszej klasie `WykonawcaAgenta` metoda `_wykonaj_narzedzie` łapie `ValidationError` i zwraca modelowi **czytelny, naprawczy komunikat błędu jako zwykły wynik narzędzia** (np. `"Błąd walidacji argumentów narzędzia 'status': String should match pattern '^ORD-\\d{4}$'"`). W kolejnym obrocie pętli model czyta ten komunikat, natychmiast poprawia format na `"ORD-1024"` i kończy zadanie sukcesem bez udziału użytkownika!

## 2. Idempotentność, bezpieczniki budżetu i pauza Human-in-the-Loop

```mermaid
stateDiagram-v2
    [*] --> KrokModelu
    KrokModelu --> BudgetExceeded : koszt > max_koszt_usd
    KrokModelu --> MaxSteps : kroki >= max_krokow
    KrokModelu --> Completed : brak tool_call
    KrokModelu --> WalidacjaArg : jest tool_call
    WalidacjaArg --> KrokModelu : blad walidacji (feedback)
    WalidacjaArg --> WaitingApproval : wymaga_zatwierdzenia=True
    WaitingApproval --> WykonajNarzedzie : operator ZATWIERDZIL
    WaitingApproval --> KrokModelu : operator ODRZUCIL
    WalidacjaArg --> WykonajNarzedzie : akcja tylko do odczytu
    WykonajNarzedzie --> KrokModelu : wynik lub IDEMPOTENT_REPLAY
```

Spójrz na trzy krytyczne bariery produkcyjne widoczne na powyższym diagramie stanów:

1. **Idempotentność akcji zapisu (`klucz_idempotentnosci`):** sieci zrywają połączenia, modele po wznowieniu potrafią powtórzyć wywołanie narzędzia `zwrot(id_zamowienia="ORD-1024", kwota_pln=250.0)`, a użytkownik potrafi dwa razy kliknąć „Zatwierdź”. Jeśli narzędzie finansowe lub wysyłające e-mail nie sprawdza unikalnego `klucz_idempotentnosci` (zapisywanego na produkcji w tabeli PostgreSQL z `UNIQUE` lub w Redisie), ten sam klient dostanie zwrot 250 PLN **dwukrotnie**! W naszym `WykonawcaAgenta` ponowne wywołanie z tym samym kluczem zwraca zapisany wcześniej rezultat z prefiksem `[IDEMPOTENT_REPLAY]` bez ponownego wykonania funkcji `wykonaj_zwrot`.
2. **Dwa niezależne bezpieczniki zatrzymania (`max_krokow` oraz `max_koszt_usd`):** sam limit kroków (np. `max_krokow = 10`) nie chroni budżetu, jeśli kontekst urósł do 100 000 tokenów i dwa kroki kosztują już \$0,80. Sam limit budżetu nie chroni przed zacięciem taniego modelu w 200-krokowej pętli po \$0,0005. Dopiero **oba** bezpieczniki razem gwarantują twardy górny sufit czasu i pieniędzy na jedno wywołanie agenta.
3. **Human-in-the-Loop (HITL) dla akcji destrukcyjnych:** narzędzia dzielimy na bezpieczne operacje **tylko do odczytu** (`wymaga_zatwierdzenia=False`, np. `status`) oraz operacje **zmieniające stan świata** (`wymaga_zatwierdzenia=True`, np. `zwrot`, wysłanie maila do klienta, usunięcie rekordu). Gdy model prosi o akcję destrukcyjną:
   - najpierw walidujemy jej argumenty w `Pydantic` (nie budź operatora dla zepsutego wywołania — pozwól modelowi najpierw poprawić argumenty!),
   - następnie **pauzujemy** pętlę i zwracamy serializowalny obiekt `StanAgenta(status="waiting_approval", oczekujaca_akcja=...)`. Pieniądze **nie** są wysłane, dopóki operator nie wznowi agenta flagą `zatwierdzono_oczekujaca=True` (lub nie odrzuci akcji, co informuje model `OPERATOR_ODRZUCIL`).

Kiedy **nie** stosować pauzy HITL na każdej akcji? Jeśli w systemie wsparcia 95% zapytań dotyczy wyłącznie sprawdzenia statusu przesyłki albo wygenerowania szkicu odpowiedzi (który i tak widzi tylko konsultant), pauzowanie akcji read-only zabiłoby całą wartość automatyzacji. HITL nakładaj chirurgicznie na operacje nieodwracalne lub przekraczające próg finansowy (np. zwrot > 200 PLN).

## 3. Kompletny kod, weryfikacja i test mutacyjny

Poniżej znajdują się pełne pliki z katalogu `code/02-tool-use-i-hitl/`.

```toml
# plik: 02-tool-use-i-hitl/pyproject.toml
[project]
name = "m08-tool-use-i-hitl"
version = "0.1.0"
description = "Moduł 8, Lekcja 2: ręczna pętla Tool Use, walidacja argumentów, idempotentność, budżet i HITL."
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
# plik: 02-tool-use-i-hitl/petla_agenta.py
"""Ręczna pętla agenta Tool Use z walidacją Pydantic, idempotentnością, budżetem i HITL."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, ValidationError


class ArgumentyZwrotu(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id_zamowienia: str = Field(pattern=r"^ORD-\d{4}$")
    kwota_pln: float = Field(gt=0.0, le=5000.0)
    klucz_idempotentnosci: str = Field(min_length=4, max_length=64)


class ArgumentyStatusu(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id_zamowienia: str = Field(pattern=r"^ORD-\d{4}$")


@dataclass(frozen=True, slots=True)
class WywolanieNarzedzia:
    nazwa: str
    argumenty: dict[str, object]


@dataclass(frozen=True, slots=True)
class KrokModelu:
    """Wynik pojedynczej iteracji modelu: albo prośba o narzędzie, albo finalna odpowiedź."""

    koszt_usd: float
    wywolanie_narzedzia: WywolanieNarzedzia | None = None
    odpowiedz_koncowa: str | None = None


class SilnikDecyzyjnyAgenta(Protocol):
    def nastepny_krok(self, historia: list[dict[str, str]]) -> KrokModelu: ...


@dataclass(frozen=True, slots=True)
class DefinicjaNarzedzia:
    nazwa: str
    opis: str
    schemat: type[BaseModel]
    funkcja: Callable[[BaseModel], str]
    wymaga_zatwierdzenia: bool = False


@dataclass(slots=True)
class StanAgenta:
    status: Literal["completed", "waiting_approval", "budget_exceeded", "max_steps_exceeded"]
    odpowiedz: str | None = None
    oczekujaca_akcja: WywolanieNarzedzia | None = None
    kroki_wykonane: int = 0
    laczny_koszt_usd: float = 0.0
    historia: list[dict[str, str]] = field(default_factory=list)


class WykonawcaAgenta:
    """Deterministyczna pętla Tool Use z walidacją, idempotentnością, limitami i pauzą HITL."""

    def __init__(
        self,
        narzedzia: list[DefinicjaNarzedzia],
        *,
        max_krokow: int = 5,
        max_koszt_usd: float = 0.25,
    ) -> None:
        self._narzedzia = {n.nazwa: n for n in narzedzia}
        self._max_krokow = max_krokow
        self._max_koszt_usd = max_koszt_usd
        self._wykonane_klucze_idempotentnosci: dict[str, str] = {}

    def _wykonaj_narzedzie(self, wywolanie: WywolanieNarzedzia) -> tuple[bool, str]:
        """Zwraca (czy_sukces, wynik_lub_blad_naprawczy_dla_modelu)."""
        defn = self._narzedzia.get(wywolanie.nazwa)
        if defn is None:
            dostepne = sorted(self._narzedzia)
            return False, f"Nieznane narzędzie '{wywolanie.nazwa}'. Dostępne: {dostepne}"

        try:
            zwalidowane = defn.schemat.model_validate(wywolanie.argumenty)
        except ValidationError as err:
            return False, f"Błąd walidacji argumentów narzędzia '{wywolanie.nazwa}': {err}"

        # Ochrona idempotentności: ten sam klucz nigdy nie wykonuje przelewu/zwrotu dwa razy!
        klucz = getattr(zwalidowane, "klucz_idempotentnosci", None)
        if isinstance(klucz, str) and klucz in self._wykonane_klucze_idempotentnosci:
            poprzedni = self._wykonane_klucze_idempotentnosci[klucz]
            return True, f"[IDEMPOTENT_REPLAY] {poprzedni}"

        wynik = defn.funkcja(zwalidowane)
        if isinstance(klucz, str):
            self._wykonane_klucze_idempotentnosci[klucz] = wynik
        return True, wynik

    def uruchom(
        self,
        zadanie: str,
        silnik: SilnikDecyzyjnyAgenta,
        *,
        stan_poczatkowy: StanAgenta | None = None,
        zatwierdzono_oczekujaca: bool = False,
    ) -> StanAgenta:
        """Uruchamia lub wznawia pętlę agenta po decyzji Human-in-the-Loop."""
        stan = stan_poczatkowy or StanAgenta(
            status="completed",
            historia=[{"role": "user", "content": zadanie}],
        )

        # Wznowienie po pauzie HITL: wykonaj zatwierdzoną akcję przed kolejnym krokiem modelu
        if stan.status == "waiting_approval" and stan.oczekujaca_akcja is not None:
            if not zatwierdzono_oczekujaca:
                stan.historia.append(
                    {
                        "role": "tool",
                        "content": "OPERATOR_ODRZUCIL: Akcja zablokowana przez człowieka.",
                    }
                )
                stan.oczekujaca_akcja = None
            else:
                _, wynik = self._wykonaj_narzedzie(stan.oczekujaca_akcja)
                stan.historia.append({"role": "tool", "content": wynik})
                stan.oczekujaca_akcja = None

        while stan.kroki_wykonane < self._max_krokow:
            krok = silnik.nastepny_krok(stan.historia)
            stan.kroki_wykonane += 1
            stan.laczny_koszt_usd = round(stan.laczny_koszt_usd + krok.koszt_usd, 6)

            if stan.laczny_koszt_usd > self._max_koszt_usd:
                stan.status = "budget_exceeded"
                return stan

            if krok.wywolanie_narzedzia is None:
                stan.status = "completed"
                stan.odpowiedz = krok.odpowiedz_koncowa or ""
                return stan

            wyw = krok.wywolanie_narzedzia
            defn = self._narzedzia.get(wyw.nazwa)
            if defn is not None and defn.wymaga_zatwierdzenia:
                # Waliduj argumenty zanim w ogóle przerwiesz pracę człowiekowi!
                try:
                    defn.schemat.model_validate(wyw.argumenty)
                except ValidationError as err:
                    stan.historia.append({"role": "tool", "content": f"Błąd argumentów: {err}"})
                    continue
                stan.status = "waiting_approval"
                stan.oczekujaca_akcja = wyw
                return stan

            _, wynik_narzedzia = self._wykonaj_narzedzie(wyw)
            stan.historia.append({"role": "tool", "content": wynik_narzedzia})

        stan.status = "max_steps_exceeded"
        return stan
```

```python
# plik: 02-tool-use-i-hitl/test_petla_agenta.py
"""Testy pętli agenta: samonaprawa błędnych argumentów, HITL, idempotentność i limity."""

from __future__ import annotations

from pydantic import BaseModel

from petla_agenta import (
    ArgumentyStatusu,
    ArgumentyZwrotu,
    DefinicjaNarzedzia,
    KrokModelu,
    WykonawcaAgenta,
    WywolanieNarzedzia,
)


class SkryptowySilnik:
    """Deterministyczny zamiennik modelu zwracający kolejno zaplanowane kroki."""

    def __init__(self, kroki: list[KrokModelu]) -> None:
        self._kroki = list(kroki)

    def nastepny_krok(self, historia: list[dict[str, str]]) -> KrokModelu:
        return self._kroki.pop(0)


def test_agent_naprawia_bledny_argument_pauzuje_hitl_i_chroni_idempotentnosc() -> None:
    wykonane_zwroty: list[str] = []

    def sprawdz_status(arg: BaseModel) -> str:
        assert isinstance(arg, ArgumentyStatusu)
        return f"Zamówienie {arg.id_zamowienia}: opłacone 250 PLN"

    def wykonaj_zwrot(arg: BaseModel) -> str:
        assert isinstance(arg, ArgumentyZwrotu)
        wykonane_zwroty.append(arg.id_zamowienia)
        return f"Zwrócono {arg.kwota_pln} PLN dla {arg.id_zamowienia}"

    wykonawca = WykonawcaAgenta(
        narzedzia=[
            DefinicjaNarzedzia("status", "Sprawdza status", ArgumentyStatusu, sprawdz_status),
            DefinicjaNarzedzia(
                "zwrot",
                "Wykonuje zwrot pieniędzy",
                ArgumentyZwrotu,
                wykonaj_zwrot,
                wymaga_zatwierdzenia=True,
            ),
        ],
        max_krokow=6,
        max_koszt_usd=0.50,
    )

    silnik = SkryptowySilnik(
        [
            # Krok 1: model podaje zły format ID -> pętla NIE pada, oddaje błąd naprawczy!
            KrokModelu(0.01, WywolanieNarzedzia("status", {"id_zamowienia": "ZLE-ID"})),
            # Krok 2: model poprawia ID -> sukces
            KrokModelu(0.01, WywolanieNarzedzia("status", {"id_zamowienia": "ORD-1024"})),
            # Krok 3: model prosi o destrukcyjny zwrot -> PAUZA HITL!
            KrokModelu(
                0.02,
                WywolanieNarzedzia(
                    "zwrot",
                    {
                        "id_zamowienia": "ORD-1024",
                        "kwota_pln": 250.0,
                        "klucz_idempotentnosci": "ref-ord-1024",
                    },
                ),
            ),
            # Krok 4 (po wznowieniu): ponowne wywołanie tego samego klucza -> IDEMPOTENT_REPLAY
            KrokModelu(
                0.02,
                WywolanieNarzedzia(
                    "zwrot",
                    {
                        "id_zamowienia": "ORD-1024",
                        "kwota_pln": 250.0,
                        "klucz_idempotentnosci": "ref-ord-1024",
                    },
                ),
            ),
            KrokModelu(0.01, odpowiedz_koncowa="Zwrot dla ORD-1024 został zrealizowany."),
        ]
    )

    stan_pauza = wykonawca.uruchom("Zwróć pieniądze za ORD-1024", silnik)
    assert stan_pauza.status == "waiting_approval"
    assert stan_pauza.oczekujaca_akcja is not None
    assert stan_pauza.oczekujaca_akcja.nazwa == "zwrot"
    # Pieniądze NIE mogły zostać wysłane przed zatwierdzeniem człowieka!
    assert wykonane_zwroty == []

    # Operator zatwierdza pierwszą akcję -> agent robi krok 4 (powtórka klucza), pauzuje ponownie
    stan_pauza2 = wykonawca.uruchom(
        "Zwróć pieniądze za ORD-1024",
        silnik,
        stan_poczatkowy=stan_pauza,
        zatwierdzono_oczekujaca=True,
    )
    assert stan_pauza2.status == "waiting_approval"
    assert wykonane_zwroty == ["ORD-1024"]

    # Nawet przy ponownym zatwierdzeniu duplikatu ten sam klucz NIE robi drugiego przelewu!
    stan_koniec = wykonawca.uruchom(
        "Zwróć pieniądze za ORD-1024",
        silnik,
        stan_poczatkowy=stan_pauza2,
        zatwierdzono_oczekujaca=True,
    )
    assert stan_koniec.status == "completed"
    assert wykonane_zwroty == ["ORD-1024"]
    assert any("IDEMPOTENT_REPLAY" in h["content"] for h in stan_koniec.historia)


def test_bezpiecznik_budzetu_i_limit_krokow_zatrzymuja_petle() -> None:
    def status(_: BaseModel) -> str:
        return "ok"

    wykonawca_budzet = WykonawcaAgenta(
        [DefinicjaNarzedzia("status", "status", ArgumentyStatusu, status)],
        max_krokow=10,
        max_koszt_usd=0.05,
    )
    drogie_kroki = [
        KrokModelu(0.03, WywolanieNarzedzia("status", {"id_zamowienia": "ORD-0001"}))
        for _ in range(5)
    ]
    stan_b = wykonawca_budzet.uruchom("test", SkryptowySilnik(drogie_kroki))
    assert stan_b.status == "budget_exceeded"
    assert stan_b.kroki_wykonane == 2

    wykonawca_kroki = WykonawcaAgenta(
        [DefinicjaNarzedzia("status", "status", ArgumentyStatusu, status)],
        max_krokow=3,
        max_koszt_usd=10.0,
    )
    tanie_kroki = [
        KrokModelu(0.001, WywolanieNarzedzia("status", {"id_zamowienia": "ORD-0001"}))
        for _ in range(10)
    ]
    stan_k = wykonawca_kroki.uruchom("test", SkryptowySilnik(tanie_kroki))
    assert stan_k.status == "max_steps_exceeded"
    assert stan_k.kroki_wykonane == 3
```

Wszystkie testy przeszły w `0.23s` z zerem błędów `ruff` i `mypy --strict`. W **teście mutacyjnym** wyłączyliśmy sprawdzanie `klucz_idempotentnosci` (`if False:`) — test natychmiast wyleciał z `AssertionError: assert ['ORD-1024', 'ORD-1024'] == ['ORD-1024']`, pokazując realny błąd podwójnego zwrotu pieniędzy (szczegóły w [dzienniku weryfikacji](weryfikacja/02-petla-tool-use-budzet-i-hitl.md)).

> [!NOTE] [TODO: LIVE-API]
> Przebieg tej samej pętli narzędziowej na żywo z realnym Tool Use OpenAI / Anthropic / Gemini został odroczony do Fazy 2 jako pozycja **`API-08-01`** w [TODO_LIVE_API.md](../TODO_LIVE_API.md) (szacowany koszt: ok. \$0,04).

## Ćwiczenia

1. **Test odrzucenia przez operatora (`zatwierdzono_oczekujaca=False`):** Dopisz w `test_petla_agenta.py` test weryfikujący ścieżkę, w której operator klika „Odrzuć” przy zwrocie 250 PLN — potwierdź, że `wykonane_zwroty == []`, a w historii pojawia się komunikat `OPERATOR_ODRZUCIL`, po którym model może grzecznie poinformować użytkownika o odmowie.
2. **Warunkowe HITL powyżej progu kwotowego:** W wielu firmach e-commerce drobne zwroty do 100 PLN agent wykonuje automatycznie, a dopiero kwoty > 100 PLN wymagają zatwierdzenia przez człowieka. Zaprojektuj zamianę flagi `wymaga_zatwierdzenia: bool` na predykat `czy_wymaga_zatwierdzenia: Callable[[BaseModel], bool] | None = None` i pokaż, jak napisać warunek dla `ArgumentyZwrotu`.
3. **Wykrywanie zapętlenia (*loop detection*):** Co jeśli model wywołuje dokładnie to samo narzędzie z dokładnie tymi samymi argumentami 3 razy z rzędu, bo nie rozumie wyniku? Jak dodasz do `WykonawcaAgenta` detektor identycznych wywołań przerywający pętlę wcześniej niż `max_krokow`?

<details>
<summary>Rozwiązania referencyjne</summary>

1. **Ścieżka odrzucenia HITL:**
   - Wznawiasz `wykonawca.uruchom(..., stan_poczatkowy=stan_pauza, zatwierdzono_oczekujaca=False)` ze skryptowym krokiem końcowym `KrokModelu(0.01, odpowiedz_koncowa="Operator nie zatwierdził zwrotu.")`. `wykonane_zwroty` pozostaje puste `[]`, a `any("OPERATOR_ODRZUCIL" in h["content"] for h in stan.historia)` jest `True`.

2. **Predykat progowy HITL:**
   - W `DefinicjaNarzedzia` dodajesz `czy_wymaga_zatwierdzenia: Callable[[BaseModel], bool] | None = None`. Dla `zwrot` przekazujesz `lambda arg: isinstance(arg, ArgumentyZwrotu) and arg.kwota_pln > 100.0`. Po zwalidowaniu `zwalidowane = defn.schemat.model_validate(...)` sprawdzasz `if defn.czy_wymaga_zatwierdzenia and defn.czy_wymaga_zatwierdzenia(zwalidowane):` → pauza HITL.

3. **Detektor zapętlenia:**
   - Zapisuj w `StanAgenta` listę podpisów ostatnich wywołań `(wyw.nazwa, json.dumps(wyw.argumenty, sort_keys=True))`. Jeśli dwa kolejne wywołania są identyczne (dla narzędzia bez efektów ubocznych), zamiast wykonywać je po raz trzeci dopisz do historii ostrzeżenie naprawcze lub zakończ pętlę statusem `loop_detected`.

</details>

## Ściągawka

| Element pętli agenta | Dlaczego jest obowiązkowy | Co psuje jego brak |
| :--- | :--- | :--- |
| Walidacja `Pydantic` + feedback | Model potrafi poprawić zły format w kolejnym kroku | Crash HTTP 500 albo błędny zapis do API |
| `klucz_idempotentnosci` | Powtórzenia i wznowienia HITL są normą w sieci | Podwójny przelew / podwójny zwrot pieniędzy |
| `max_krokow` + `max_koszt_usd` | Chronią czas i kartę kredytową z dwóch stron | Nieskończona pętla i rachunek na setki dolarów |
| Pauza HITL (`waiting_approval`) | Oddziela odczyt od akcji nieodwracalnych | Nieautoryzowane przelewy lub usunięcie danych |

## Podsumowanie

1. Zbudowałeś od zera kompletny silnik agentowy Tool Use w ~130 liniach czystego Pythona — dzięki temu w Module 9 będziesz dokładnie rozumiał, co pod maską robią `PydanticAI` i `LangGraph`.
2. Zamiast wywalać wyjątek przy błędnych argumentach z modelu, produkcyjna pętla zwraca zwięzły błąd naprawczy w roli `tool`, umożliwiając modelowi samokorektę.
3. Klucz idempotentności (zweryfikowany testem mutacyjnym), podwójny bezpiecznik `max_krokow` + `max_koszt_usd` oraz pauza **Human-in-the-Loop** to minimum bezpieczeństwa każdego agenta z dostępem do narzędzi zapisujących stan.

---

**Poprzednia lekcja:** [1. Kiedy Workflow, a kiedy Agent: 5 produkcyjnych wzorców w czystym Pythonie](01-wzorce-workflow-vs-agenty.md) · **Następny moduł:** [Moduł 9: MCP (Model Context Protocol v2), `PydanticAI` i `LangGraph`](../09-mcp-pydanticai-langgraph/README.md) · [Spis treści modułu](README.md) · [Spis treści serii](../README.md)
