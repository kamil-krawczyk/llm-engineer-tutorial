---
id: llm-eng-08-01
title: Kiedy Workflow, a kiedy Agent — 5 produkcyjnych wzorców w czystym Pythonie
difficulty: Średni
section: Część IV — Agenci, Tool Use i MCP
prerequisites:
  - ../05-context-engineering-i-structured-outputs/02-reasoning-models-i-structured-outputs.md
---

# 1. Kiedy Workflow, a kiedy Agent: 5 produkcyjnych wzorców w czystym Pythonie

## Informacje o module

- **Poziom trudności:** Średni.
- **Wymagania wstępne:** [Moduł 2 (`asyncio.TaskGroup`)](../02-python-async-fastapi-dane/01-gil-asyncio-i-httpx-respx.md) oraz [Moduł 5 (Structured Outputs)](../05-context-engineering-i-structured-outputs/02-reasoning-models-i-structured-outputs.md). Nie musisz znać żadnych frameworków agentowych — piszemy czysty Python.
- **Cele nauki:** Po tej lekcji potrafisz:
  1. Udowodnić rachunkiem prawdopodobieństwa, dlaczego wielokrokowy, w pełni autonomiczny agent ma dramatycznie niższą niezawodność i wyższy koszt niż deterministyczny workflow o ustalonej strukturze.
  2. Rozróżnić 5 kluczowych wzorców produkcyjnych (**Chaining**, **Routing**, **Parallelization**, **Orchestrator–Worker**, **Evaluator–Optimizer**) i dobrać właściwy do problemu biznesowego.
  3. Zaimplementować w czystym Pythonie (`asyncio.TaskGroup` + `Pydantic v2`) wzorce Routing z progiem pewności i eskalacją do człowieka, Parallelization skracający czas 3× oraz Evaluator–Optimizer z twardym limitem iteracji.

---

W 2025–2026 roku największą pułapką architektoniczną w projektach AI stało się rzucanie „autonomicznego agenta” na każdy problem biznesowy. Zespół dostaje proste zadanie: przeczytać zgłoszenie klienta, sprawdzić kategorię i wygenerować odpowiedź z bazy wiedzy. Zamiast 3 deterministycznych kroków w Pythonie stawia pełnego agenta z 12 narzędziami i otwartą pętlą `while`. Efekt jest zawsze ten sam: zamiast 0,8 sekundy i \$0,004 system wykonuje losowo 5–9 kroków, kosztuje \$0,08, a co piąte zapytanie gubi się w ślepej uliczce.

Doświadczeni inżynierowie AI (w tym słynny przewodnik architektoniczny Anthropic *Building Effective Agents*) dzielą systemy na dwie kategorie:
- **Workflows (przepływy deterministyczne):** kolejność kroków i wywołań narzędzi jest zakodowana na sztywno w Twoim Pythonie; model LLM podejmuje wyłącznie ściśle zdefiniowane, lokalne decyzje w konkretnych węzłach.
- **Agents (agenty autonomiczne):** sam model LLM w pętli decyduje, jakie narzędzia wywołać, w jakiej kolejności, czy pobrać więcej danych i kiedy zakończyć zadanie.

## 1. Matematyka niezawodności: dlaczego workflow wygrywa w 80% projektów

Zanim otworzysz pętlę autonomiczną, policz prosty iloczyn prawdopodobieństw. Załóżmy, że pojedyncza decyzja modelu LLM (wybór właściwego narzędzia + poprawne argumenty + trafna interpretacja wyniku) udaje się w bardzo dobrych **90% przypadków** ($p = 0{,}90$).
- W prostym, 2-krokowym **workflow** (klasyfikacja → generacja odpowiedzi): niezawodność całego procesu wynosi $0{,}90^2 = 0{,}81$ (**81%**, a z deterministycznym sprawdzeniem schematu nawet > 92%).
- W otwartym, 8-krokowym **agencie autonomicznym**: niezawodność bez pętli naprawczych spada wykładniczo do $0{,}90^8 \approx 0{,}430$ (**43,0%**)! Ponadto każdy kolejny krok w pętli agenta wysyła ponownie całą rosnącą historię poprzednich kroków i wyników narzędzi, przez co koszt tokenów wejściowych rośnie **kwadratowo** ($O(K^2)$ dla $K$ kroków), a nie liniowo!

Policzmy to dokładnie: jeśli każdy krok dokłada 1 500 tokenów wyniku narzędzia do historii o początkowej wielkości 2 000 tokenów, to w 6-krokowym agencie wyślesz łącznie $2000 + 3500 + 5000 + 6500 + 8000 + 9500 = 34\thinspace 500$ tokenów wejściowych (zamiast ok. 4 000 w zwięzłym workflow) — przy czym czas oczekiwania użytkownika to suma wszystkich 6 wywołań sekwencyjnych (6 × 2 s = 12 s).

Kiedy więc **warto** (a wręcz trzeba) użyć prawdziwego agenta (Lekcja 2 i Moduł 9)? Wyłącznie wtedy, gdy **liczba i kolejność kroków nie jest znana z góry** — np. asystent programistyczny debugujący nieznany błąd w repozytorium (musi sam zdecydować, jakie pliki przeczytać, jaki test odpalić i co poprawić) albo analityk łączący dane z CRM, bazy dokumentów i systemu biletowego w zależności od tego, co odkryje po drodze.

## 2. Pięć produkcyjnych wzorców workflow

Zanim sięgniesz po pełną autonomię, sprawdź, czy Twój problem nie mieści się w jednym z pięciu sprawdzonych wzorców:

```mermaid
flowchart LR
    subgraph "Routing"
        R0["Wejście"] --> R1["Klasyfikator (Pydantic)"]
        R1 -->|"pewnosc >= 0.75"| R2["Wyspecjalizowany handler"]
        R1 -->|"pewnosc < 0.75"| R3["Eskalacja do człowieka"]
    end
    subgraph "Parallelization"
        P0["Umowa"] --> P1["TaskGroup: 3 analizy naraz"]
        P1 --> P2["Scalony raport"]
    end
```

1. **Prompt Chaining (Łańcuch):** rozbicie złożonego zadania na 2–3 proste kroki sekwencyjne (np. wyciągnij fakty z dokumentu → sprawdź w Pythonie spójność liczb → sformatuj maila). Pomiędzy krokami stawiasz tanie bramki walidacyjne w kodzie.
2. **Routing (Kierowanie ruchem):** szybki, tani klasyfikator (`gemini-2.5-flash` / `gpt-4.1-mini` z `Structured Outputs`) kieruje zapytanie na właściwą ścieżkę biznesową i właściwy model (proste FAQ → tani model; sporna reklamacja → Frontier + kontekst prawny). Krytycznym detalem produkcyjnym w naszej funkcji `workflow_routing` jest **próg pewności (`prog_pewnosci = 0.75`)**: gdy klasyfikator jest niepewny, system świadomie nie zgaduje, lecz eskaluje sprawę do człowieka.
3. **Parallelization (Równoległość — *Sectioning* / *Voting*):** w naszej funkcji `workflow_parallelization` uruchamiamy trzy niezależne analizy tej samej umowy (streszczenie, ryzyka prawne, dane finansowe) równolegle w `asyncio.TaskGroup`. Zamiast czekać $3 \times 3\text{ s} = 9\text{ s}$ sekwencyjnie, całość kończy się w czasie najwolniejszego wywołania (**~3 s**), a każdy prompt jest krótki i wyspecjalizowany, co podnosi trafność i ułatwia ewaluację.
4. **Orchestrator–Worker:** centralny model rozbija otwarte zadanie na dynamiczną listę podzadań (np. „przeanalizuj 5 wskazanych plików w PR”), a równoległe workery wykonują je osobno i oddają wyniki do syntezy końcowej.
5. **Evaluator–Optimizer (Generator + Krytyk):** jeden model tworzy szkic odpowiedzi, drugi (lub deterministyczny weryfikator cytowań z Modułu 7!) ocenia szkic i w razie błędów odsyła konkretne uwagi do poprawki. Zawsze z **twardym limitem iteracji (`max_iteracji = 2..3`)** — bez niego dwie uparte pętle potrafią kłócić się w nieskończoność!

## 3. Kompletny kod, weryfikacja i test mutacyjny

Poniżej znajdują się pełne pliki z katalogu `code/01-wzorce-workflow/`. Zwróć uwagę na drobny detal `mypy --strict`, który złapaliśmy podczas weryfikacji: `asyncio.TaskGroup.create_task` wymaga konkretnego `Coroutine`, a nie ogólnego `Awaitable`, dlatego funkcja pomocnicza `async def _wywolaj(fn)` czysto opakowuje dowolną asynchroniczną funkcję wywołującą.

```toml
# plik: 01-wzorce-workflow/pyproject.toml
[project]
name = "m08-wzorce-workflow"
version = "0.1.0"
description = "Moduł 8, Lekcja 1: 5 produkcyjnych wzorców workflow w czystym Pythonie (asyncio + Pydantic)."
requires-python = ">=3.12"
dependencies = [
    "pydantic>=2.10.0",
]

[dependency-groups]
dev = [
    "mypy>=1.14.0",
    "pytest>=8.3.0",
    "pytest-asyncio>=0.25.0",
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
asyncio_mode = "auto"
asyncio_default_fixture_loop_scope = "function"
```

```python
# plik: 01-wzorce-workflow/wzorce_workflow.py
"""Produkcyjne wzorce workflow w czystym Pythonie: Routing, Parallelization, Evaluator-Optimizer."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field


class DecyzjaRoutingu(BaseModel):
    model_config = ConfigDict(frozen=True)

    sciezka: Literal["zwroty", "wsparcie_tech", "sprzedaz"]
    pewnosc: float = Field(ge=0.0, le=1.0)


class OcenaKrytyka(BaseModel):
    model_config = ConfigDict(frozen=True)

    zaakceptowano: bool
    uwagi: str = ""


class ModelTekstowy(Protocol):
    async def generuj(self, prompt: str) -> str: ...


async def workflow_routing(
    wiadomosc: str,
    klasyfikator: Callable[[str], Awaitable[DecyzjaRoutingu]],
    obsluga: dict[str, Callable[[str], Awaitable[str]]],
    *,
    prog_pewnosci: float = 0.75,
) -> tuple[str, str]:
    """Wzorzec Routing: kieruje sprawę do wyspecjalizowanego potoku lub eskaluje przy niskiej
    pewności."""
    decyzja = await klasyfikator(wiadomosc)
    if decyzja.pewnosc < prog_pewnosci:
        return "eskalacja_czlowiek", f"Niska pewność ({decyzja.pewnosc:.2f}) — przekazano do osoby."
    handler = obsluga[decyzja.sciezka]
    wynik = await handler(wiadomosc)
    return decyzja.sciezka, wynik


@dataclass(frozen=True, slots=True)
class RaportRownolegly:
    streszczenie: str
    ryzyka_prawne: str
    dane_finansowe: str


async def workflow_parallelization(
    dokument: str,
    *,
    analizuj_streszczenie: Callable[[str], Awaitable[str]],
    analizuj_ryzyka: Callable[[str], Awaitable[str]],
    analizuj_finanse: Callable[[str], Awaitable[str]],
) -> RaportRownolegly:
    """Wzorzec Parallelization (Sectioning): 3 niezależne wywołania równolegle w TaskGroup."""
    async def _wywolaj(fn: Callable[[str], Awaitable[str]]) -> str:
        return await fn(dokument)

    async with asyncio.TaskGroup() as grupa:
        t_streszczenie = grupa.create_task(_wywolaj(analizuj_streszczenie))
        t_ryzyka = grupa.create_task(_wywolaj(analizuj_ryzyka))
        t_finanse = grupa.create_task(_wywolaj(analizuj_finanse))
    return RaportRownolegly(
        streszczenie=t_streszczenie.result(),
        ryzyka_prawne=t_ryzyka.result(),
        dane_finansowe=t_finanse.result(),
    )


@dataclass(frozen=True, slots=True)
class WynikOptymalizacji:
    tekst_koncowy: str
    liczba_iteracji: int
    zaakceptowany: bool


async def workflow_evaluator_optimizer(
    zadanie: str,
    *,
    generator: Callable[[str, str | None], Awaitable[str]],
    ewaluator: Callable[[str], Awaitable[OcenaKrytyka]],
    max_iteracji: int = 3,
) -> WynikOptymalizacji:
    """Wzorzec Evaluator-Optimizer: pętla poprawy odpowiedzi z twardym limitem iteracji."""
    if max_iteracji < 1:
        raise ValueError("max_iteracji musi wynosić co najmniej 1.")

    poprzednie_uwagi: str | None = None
    ostatni_szkic = ""

    for iteracja in range(1, max_iteracji + 1):
        ostatni_szkic = await generator(zadanie, poprzednie_uwagi)
        ocena = await ewaluator(ostatni_szkic)
        if ocena.zaakceptowano:
            return WynikOptymalizacji(
                tekst_koncowy=ostatni_szkic,
                liczba_iteracji=iteracja,
                zaakceptowany=True,
            )
        poprzednie_uwagi = ocena.uwagi

    return WynikOptymalizacji(
        tekst_koncowy=ostatni_szkic,
        liczba_iteracji=max_iteracji,
        zaakceptowany=False,
    )
```

```python
# plik: 01-wzorce-workflow/test_wzorce_workflow.py
"""Testy deterministycznych wzorców workflow: Routing, Parallelization, Evaluator-Optimizer."""

from __future__ import annotations

import asyncio
import time

from wzorce_workflow import (
    DecyzjaRoutingu,
    OcenaKrytyka,
    workflow_evaluator_optimizer,
    workflow_parallelization,
    workflow_routing,
)


async def test_routing_eskaluje_przy_niskiej_pewnosci() -> None:
    async def klasyfikuj_pewnie(_: str) -> DecyzjaRoutingu:
        return DecyzjaRoutingu(sciezka="zwroty", pewnosc=0.92)

    async def klasyfikuj_niepewnie(_: str) -> DecyzjaRoutingu:
        return DecyzjaRoutingu(sciezka="zwroty", pewnosc=0.51)

    async def obsluz_zwrot(msg: str) -> str:
        return f"ZWROT_OK:{msg}"

    sciezka1, odp1 = await workflow_routing(
        "Chcę zwrócić towar", klasyfikuj_pewnie, {"zwroty": obsluz_zwrot}
    )
    assert sciezka1 == "zwroty"
    assert odp1 == "ZWROT_OK:Chcę zwrócić towar"

    sciezka2, _ = await workflow_routing(
        "Niejasna sprawa", klasyfikuj_niepewnie, {"zwroty": obsluz_zwrot}
    )
    assert sciezka2 == "eskalacja_czlowiek"


async def test_parallelization_wykonuje_trzy_analizy_rownolegle() -> None:
    async def powolna_analiza(etykieta: str) -> str:
        await asyncio.sleep(0.05)
        return etykieta

    t0 = time.perf_counter()
    raport = await workflow_parallelization(
        "Umowa B2B",
        analizuj_streszczenie=lambda _: powolna_analiza("STRESZCZENIE"),
        analizuj_ryzyka=lambda _: powolna_analiza("RYZYKA"),
        analizuj_finanse=lambda _: powolna_analiza("FINANSE"),
    )
    czas_s = time.perf_counter() - t0

    assert raport.streszczenie == "STRESZCZENIE"
    assert raport.ryzyka_prawne == "RYZYKA"
    assert raport.dane_finansowe == "FINANSE"
    # Sekwencyjnie trwałoby >= 0.15s; równolegle ok. 0.05s
    assert czas_s < 0.12


async def test_evaluator_optimizer_poprawia_szkic_i_szanuje_limit_iteracji() -> None:
    async def generator(_: str, uwagi: str | None) -> str:
        if uwagi is None:
            return "Szkic bez cytowania"
        return "Poprawiony szkic [1]"

    async def ewaluator(szkic: str) -> OcenaKrytyka:
        if "[1]" in szkic:
            return OcenaKrytyka(zaakceptowano=True)
        return OcenaKrytyka(zaakceptowano=False, uwagi="Dodaj cytowanie [1].")

    wynik = await workflow_evaluator_optimizer(
        "Napisz odpowiedź",
        generator=generator,
        ewaluator=ewaluator,
        max_iteracji=3,
    )
    assert wynik.zaakceptowany is True
    assert wynik.liczba_iteracji == 2
    assert wynik.tekst_koncowy == "Poprawiony szkic [1]"

    # Gdy ewaluator zawsze odrzuca, pętla MUSI zakończyć się po max_iteracji (zero nieskończoności!)
    async def wieczny_krytyk(_: str) -> OcenaKrytyka:
        return OcenaKrytyka(zaakceptowano=False, uwagi="Nadal źle.")

    limitowany = await workflow_evaluator_optimizer(
        "Trudne",
        generator=generator,
        ewaluator=wieczny_krytyk,
        max_iteracji=2,
    )
    assert limitowany.zaakceptowany is False
    assert limitowany.liczba_iteracji == 2
```

Wszystkie 3 testy przeszły w `0.27s`, a `ruff` i `mypy --strict` potwierdziły zero błędów. W **teście mutacyjnym** wyłączyliśmy próg pewności (`if False:` zamiast `if decyzja.pewnosc < prog_pewnosci:`) — test `test_routing_eskaluje_przy_niskiej_pewnosci` natychmiast padł (`assert 'zwroty' == 'eskalacja_czlowiek'`), potwierdzając ochronę przed automatycznym procesowaniem niepewnych spraw (szczegóły w [dzienniku weryfikacji](weryfikacja/01-wzorce-workflow-vs-agenty.md)).

## Ćwiczenia

1. **Wzorzec Voting (głosowanie większościowe):** Zaimplementuj funkcję `workflow_voting(zadanie, glosujacy: list[Callable[[str], Awaitable[str]]]) -> str`, która uruchamia równolegle 3 niezależne wywołania w `asyncio.TaskGroup` i zwraca odpowiedź większościową (np. `Counter(wyniki).most_common(1)[0][0]`). Kiedy głosowanie 3 tanich modeli wygrywa ekonomicznie z 1 drogim modelem Frontier?
2. **Obsługa częściowej awarii w `workflow_parallelization`:** W obecnej wersji `TaskGroup` anuluje wszystkie 3 analizy, jeśli jedna (np. `analizuj_finanse`) rzuci timeout. Zastanów się, jak zmienić obsługę w przypadku raportu, gdzie wolisz zwrócić użytkownikowi streszczenie i ryzyka prawne z dopiskiem `"analiza finansowa chwilowo niedostępna"` zamiast błędu HTTP 500.
3. **Dobór wzorca do 3 przypadków:** Przypisz właściwy wzorzec (Chaining, Routing, Parallelization, Evaluator–Optimizer albo pełny Agent) do każdego zadania: (a) równoczesne sprawdzenie, czy odpowiedź ma PII, halucynacje i toksyczność, (b) klasyfikacja 100 000 maili na 4 działy, (c) autonomiczne rozwiązywanie zgłoszenia w Jira wymagające przeszukania kodu, logów i uruchomienia testów.

<details>
<summary>Rozwiązania referencyjne</summary>

1. **Wzorzec Voting:**
   - Uruchamiasz wszystkie `glosujacy` w `TaskGroup` (3 × \$0,0002 = \$0,0006 w czasie ~0,5 s zamiast 1 × \$0,015 na modelu Frontier). Głosowanie 3 modeli (`best-of-3` / *majority vote*) często dorównuje jakości modelu 20× droższego przy zachowaniu niskiej latencji równoległej.

2. **Graceful degradation w `Parallelization`:**
   - Owijasz każde z trzech zadań w bezpieczną funkcję `async def _bezpiecznie(fn)` z `try ... except TimeoutError: return "Analiza chwilowo niedostępna."` (albo używasz `asyncio.gather(..., return_exceptions=True)`). Zyskujesz odporność kosztem jawnej obsługi niepełnych raportów w UI.

3. **Przypisanie wzorców:**
   - (a) **Parallelization** — 3 niezależne guardrails uruchomione równolegle nie dodają sumarycznej latencji.
   - (b) **Routing** (+ Batch API z Modułu 4) — deterministyczne, tanie, przewidywalne.
   - (c) **Agent** — kolejność i liczba kroków eksploracji kodu i logów nie jest znana z góry.

</details>

## Ściągawka

| Wzorzec | Kiedy stosować | Koszt / latencja | Kluczowy bezpiecznik |
| :--- | :--- | :--- | :--- |
| **Chaining** | Stała sekwencja 2–3 kroków | Liniowy | Walidacja `Pydantic` między krokami |
| **Routing** | Kilka wyraźnych ścieżek biznesowych | Bardzo niski (tani router) | Próg pewności + eskalacja do człowieka |
| **Parallelization** | Niezależne analizy / guardrails | Czas najwolniejszej gałęzi | `asyncio.TaskGroup` + timeout |
| **Evaluator–Optimizer** | Krytyczna jakość tekstu / kodu | 1–3× koszt generatora | Twardy `max_iteracji` |
| **Agent autonomiczny** | Otwarty problem o nieznanej liczbie kroków | $O(K^2)$ tokenów wejścia | `max_steps`, `max_cost_usd`, HITL (Lekcja 2) |

## Podsumowanie

1. Zawsze zaczynaj od najprostszego deterministycznego **workflow** w czystym Pythonie — przy 90% trafności na krok niezawodność 8-krokowego agenta spada do 43%, a koszt tokenów wejściowych rośnie kwadratowo.
2. Wzorce **Routing** (z progiem pewności), **Parallelization** (`TaskGroup`) i **Evaluator–Optimizer** (z twardym limitem iteracji) rozwiązują większość realnych problemów produkcyjnych bez ciężkich frameworków.
3. W kolejnej lekcji zbudujemy od zera bezpieczną pętlę prawdziwego agenta *Tool Use* z walidacją, idempotentnością i pauzą **Human-in-the-Loop**.

---

**Poprzednia lekcja:** [Moduł 7, Lekcja 3: Agentic RAG: iteracyjne wyszukiwanie, wybór źródła (RAG / Grep / SQL) i kryteria GraphRAG](../07-enterprise-rag-rbac-sql/03-agentic-rag-i-kiedy-graphrag.md) · **Następna lekcja:** [2. Niezawodna pętla Tool Use od zera: walidacja, idempotentność, budżet i Human-in-the-Loop](02-petla-tool-use-budzet-i-hitl.md) · [Spis treści modułu](README.md) · [Spis treści serii](../README.md)
