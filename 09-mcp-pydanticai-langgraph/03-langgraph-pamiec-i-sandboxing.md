---
id: llm-eng-09-03
title: LangGraph — trwały checkpointing (SqliteSaver / AsyncPostgresSaver) i interrupt() HITL
difficulty: Zaawansowany
section: Część IV — Agenci, Tool Use, MCP i Harness Engineering
prerequisites:
  - 02-agent-w-pydanticai.md
---

# 3. Ten sam agent w `LangGraph`: trwały checkpointing (`SqliteSaver` / `PostgresSaver`) i `interrupt()` HITL

## Informacje o module

- **Poziom trudności:** Zaawansowany.
- **Wymagania wstępne:** [Lekcja 2: Agent w `PydanticAI`](02-agent-w-pydanticai.md) oraz [Moduł 8 (HITL w czystym Pythonie)](../08-wzorce-agentowe-i-tool-use/02-petla-tool-use-budzet-i-hitl.md). Pracujemy na zweryfikowanych pakietach **`langgraph 1.3.6`** i **`langgraph-checkpoint-sqlite 3.2.0`**.
- **Cele nauki:** Po tej lekcji potrafisz:
  1. Wybrać świadomie między `PydanticAI` a `LangGraph` oraz zbudować stanowy graf (`StateGraph`) z krawędziami warunkowymi.
  2. Zastosować **trwały checkpointer zapisywany na dysku (`SqliteSaver`)** oraz wzorzec produkcyjny **`AsyncPostgresSaver`**, dzięki czemu stan agenta przeżywa restart kontenera.
  3. Zaimplementować wielodniowe wstrzymywanie i wznawianie procesu **Human-in-the-Loop** przez natywne `interrupt(...)` i `Command(resume=...)` identyfikowane przez `thread_id`.

---

Gdy proces biznesowy kończy się w 3 sekundy w ramach jednego żądania HTTP, `PydanticAI` z [Lekcji 2](02-agent-w-pydanticai.md) jest narzędziem wręcz idealnym: jest lekki, świetnie typowany i ma minimalny narzut. Zderzenie ze ścianą następuje jednak w chwili, gdy proces biznesowy staje się **długowieczny i asynchroniczny względem człowieka**.

Wyobraź sobie agenta obsługującego zwrot finansowy na 750 PLN:
1. O godz. 16:40 analizuje reklamację i uznaje, że kwota przekracza próg automatycznej akceptacji (`> 200 PLN`).
2. Zatrzymuje się dokładnie w tym punkcie i wysyła na Slacka prośbę o zatwierdzenie do dyrektora finansowego.
3. O godz. 02:00 w nocy Kubernetes wykonuje *rolling deployment* i **restartuje wszystkie kontenery `FastAPI`** (pamięć RAM znika bezpowrotnie!).
4. O godz. 08:15 dyrektor klika „Zatwierdź”, a system musi wznowić dokładnie tamto wstrzymane wykonanie, podstawić decyzję `True` i sfinalizować zwrot — bez ponownego analizowania całej reklamacji od zera.

Właśnie do takich stanowych, wielokrokowych i przerywalnych przepływów powstał **`LangGraph`**.

> **Uwaga architektoniczna:** W starszych materiałach wielowarstwowa pamięć agenta, *Durable Execution* i bezpieczny *sandboxing* były mieszane z jednym przykładem grafu. W tym kursie dostały one dedykowany [Moduł 10](../10-harness-multi-agent-pamiec-i-durable-execution/README.md), dzięki czemu tutaj skupiamy się w 100% na mechanice trwałego stanu grafu `LangGraph`, checkpointerów i wzorca `interrupt()` / `Command(resume=...)`.

## 1. Kiedy `LangGraph` zamiast `PydanticAI`: stan grafu i trwały checkpointing

W przeciwieństwie do nieprzewidywalnych, całkowicie wolnych pętli agentowych, `LangGraph` jest **deterministycznym silnikiem wykonywania grafów skierowanych** (inspirowanym modelem *super-steps* z Google Pregel):
- **Jawny, serializowalny stan (`StanGrafuZgloszenia(TypedDict)`):** cały stan przepływu żyje w jednym, wyraźnie otypowanym słowniku. Ponieważ stan będzie zapisywany do bazy danych między kolejnymi krokami, **wszystkie pola w stanie muszą być serializowalne** (proste typy JSON, `str`, `float`, `bool`, listy, słowniki lub modele `Pydantic` — nigdy nie wkładaj do stanu otwartego połączenia HTTP, klienta SQL ani obiektu `asyncio.Lock`!).
- **Częściowe aktualizacje (*partial state updates*):** każdy węzeł jest zwykłą funkcją Pythona przyjmującą `state` i zwracającą **wyłącznie słownik pól, które zmienił** (np. `return {"wymaga_zatwierdzenia": True}`). Silnik `LangGraph` sam scala ten słownik z dotychczasowym stanem grafu (a dla pól z adnotacją *reducer*, np. listy wiadomości, może dopisywać nowe elementy zamiast nadpisywać listę).
- **Krawędzie warunkowe (`add_conditional_edges`):** logika routingu (`wybierz_sciezke_po_ocenie`) jest w 100% deterministycznym kodem Pythona. Decyzja, czy zwrot przekracza 200 PLN, nie zależy więc od humoru modelu językowego — to twarda reguła biznesowa zapisana w topologii grafu.
- **Łączenie `PydanticAI` + `LangGraph` w produkcji:** to **nie jest wybór „albo-albo”**! Bardzo częsty wzorzec enterprise polega na tym, że `LangGraph` zarządza makro-przepływem (stanem, gałęziami, trwałym checkpointingiem i pauzami HITL), a poszczególne węzły wywołują w środku typowanego agenta `PydanticAI` do konkretnego zadania AI (np. ekstrakcji danych lub klasyfikacji).

## 2. Checkpointery: `MemorySaver` vs `SqliteSaver` vs `AsyncPostgresSaver`

Sercem niezawodności `LangGraph` jest **checkpointer** — komponent zapisujący pełną migawkę stanu grafu po **każdym pojedynczym kroku (*super-step*)** pod unikalnym kluczem **`thread_id`**:

| Checkpointer | Gdzie zapisuje stan | Przeżywa restart podu? | Kiedy używać |
| :--- | :--- | :---: | :--- |
| **`MemorySaver`** | Wyłącznie RAM procesu | **Nie** | Tylko szybkie testy jednostkowe i lokalne eksperymenty |
| **`SqliteSaver`** (`langgraph-checkpoint-sqlite`) | Plik SQLite na dysku (np. `langgraph_checkpoints.db`) | **Tak** (na jednym węźle) | Aplikacje CLI, narzędzia lokalne, jedno-instancyjne serwisy i testy integracyjne symulujące restart |
| **`AsyncPostgresSaver`** (`langgraph-checkpoint-postgres`) | Baza PostgreSQL (tabele checkpointów + blobów) | **Tak** (w klastrze wielu podów!) | **Standard produkcyjny** w klastrach `FastAPI` / Kubernetes z wieloma replikami za load balancerem |

Zwróć uwagę na czystą architekturę naszej funkcji `zbuduj_graf_zwrotow(checkpointer: BaseCheckpointSaver[Any])`: dzięki wstrzyknięciu abstrakcji `BaseCheckpointSaver`, ten sam graf testujesz w milisekundach z `MemorySaver`, weryfikujesz przeżycie restartu z `SqliteSaver`, a na produkcji podpinasz `AsyncPostgresSaver` bez zmiany ani jednej linijki logiki biznesowej!

Dodatkowym bonusem trwałego checkpointingu jest **Time-Travel Debugging**: ponieważ checkpointer przechowuje historię wszystkich pośrednich stanów dla `thread_id`, w razie błędu na produkcji możesz odczytać dokładny stan grafu sprzed awarii, poprawić błąd w kodzie albo w stanie i wznowić wykonanie od wybranego historycznego checkpointu.

```mermaid
flowchart LR
    S((START)) --> O["ocena_ryzyka (kwota > 200?)"]
    O -->|"nie (<= 200 PLN)"| W["wykonanie (AUTO)"]
    O -->|"tak (> 200 PLN)"| H["zatwierdzenie_hitl: interrupt() -> zapis w DB"]
    H -->|"po restarcie: Command(resume=True/False)"| W
    W --> E((END))
```

## 3. Mechanika natywnego `interrupt()` i `Command(resume=...)`

Zrozumienie, **jak dokładnie `LangGraph` wstrzymuje i wznawia kod**, oszczędzi Ci jednej z najczęstszych pułapek produkcyjnych:

1. **Pauza (`interrupt(payload)`):** gdy wykonywanie dociera do `decyzja = interrupt({...})` wewnątrz `wezel_zatwierdzenia_hitl`, `LangGraph` rzuca wewnętrzny sygnał przerwania, utrwala checkpoint w SQLite/PostgreSQL pod bieżącym `thread_id` i zwraca wywołującemu słownik z kluczem `"__interrupt__"` zawierającym Twój `payload` (który backend `FastAPI` może od razu wysłać do panelu operatora lub na Slacka).
2. **Restart serwera:** między pauzą a decyzją człowieka mogą minąć 3 dni i 5 restartów kontenera. W teście `test_langgraph_przezywa_restart_procesu_dzieki_sqlite_saver` celowo **zamykamy połączenie z bazą (`conn1.close()`)** i tworzymy od zera zupełnie nowy obiekt `graf2` na tej samej bazie!
3. **Wznowienie (`Command(resume=...)`):** endpoint `POST /approvals/{thread_id}` wywołuje `graf2.invoke(Command(resume=True), config={"configurable": {"thread_id": "watek-ord-500"}})`.
4. **Krytyczny detal działania wznowienia (pułapka efektów ubocznych!):** przy wznowieniu `LangGraph` **nie skacze magicznie w środek funkcji Pythona** — zamiast tego uruchamia węzeł `wezel_zatwierdzenia_hitl` ponownie **od jego pierwszej linijki**, a gdy dojdzie do wywołania `interrupt(...)`, zamiast znowu pauzować, podstawia wartość przekazaną w `Command(resume=...)` (u nas `True` albo `False`) i przechodzi dalej do węzła `wykonanie`!
   - **Wniosek produkcyjny:** w węźle zawierającym `interrupt()` **nigdy nie umieszczaj nieidempotentnych efektów ubocznych przed wywołaniem `interrupt()`** (np. wysłania przelewu albo płatnego wywołania API), bo wykonałyby się dwukrotnie! Wszelkie akcje zewnętrzne wydzielaj do osobnego węzła *po* `interrupt()` (dokładnie tak jak nasz `wezel_wykonania`).

> **Pułapka (`mypy --strict` w `langgraph 1.3.6`):** Sygnatury węzłów przekazywanych do `StateGraph.add_node` oczekują parametru nazwanego dokładnie **`state`** (inna nazwa potrafi wywołać błąd niezgodności protokołu w `mypy --strict`), a obiekt konfiguracji powinien mieć typ `RunnableConfig` z `langchain_core.runnables`.

## 4. Kompletny kod — omówienie i symulacja restartu procesu

Poniżej znajdują się pełne pliki z katalogu `code/03-langgraph-i-pamiec/`. Zwróć uwagę na czysty podział odpowiedzialności między trzy węzły (`wezel_oceny_ryzyka`, `wezel_zatwierdzenia_hitl`, `wezel_wykonania`), wstrzykiwany `BaseCheckpointSaver` oraz test weryfikujący przetrwanie fizycznego zamknięcia procesu i połączenia DB:

```toml
# plik: 03-langgraph-i-pamiec/pyproject.toml
[project]
name = "m09-langgraph-checkpointing"
version = "0.1.0"
description = "Moduł 9, Lekcja 3: LangGraph z trwałym checkpointerem SQLite (przeżywającym restart) i interrupt() HITL."
requires-python = ">=3.12"
dependencies = [
    "langgraph>=0.3.0",
    "langgraph-checkpoint-sqlite>=2.0.0",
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
# plik: 03-langgraph-i-pamiec/graf_i_sandbox.py
"""Agent w LangGraph z trwałym checkpointerem (SqliteSaver/PostgresSaver) i interrupt() HITL."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any, Literal, TypedDict

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import interrupt


class StanGrafuZgloszenia(TypedDict):
    id_zgloszenia: str
    kwota_zwrotu_pln: float
    wymaga_zatwierdzenia: bool
    decyzja_operatora: Literal["zatwierdzono", "odrzucono", "auto"] | None
    wynik_koncowy: str


def wezel_oceny_ryzyka(state: StanGrafuZgloszenia) -> dict[str, Any]:
    """Krok 1 grafu: decyduje deterministycznie, czy kwota wymaga pauzy HITL."""
    wymaga = state["kwota_zwrotu_pln"] > 200.0
    return {"wymaga_zatwierdzenia": wymaga}


def wezel_zatwierdzenia_hitl(state: StanGrafuZgloszenia) -> dict[str, Any]:
    """Krok 2 (warunkowy): pauzuje cały graf w trwałym checkpointerze przez `interrupt()`."""
    decyzja = interrupt(
        {
            "akcja": "zwrot_pieniedzy",
            "id_zgloszenia": state["id_zgloszenia"],
            "kwota_pln": state["kwota_zwrotu_pln"],
        }
    )
    return {"decyzja_operatora": "zatwierdzono" if decyzja is True else "odrzucono"}


def wezel_wykonania(state: StanGrafuZgloszenia) -> dict[str, Any]:
    """Krok 3: finalizuje zwrot tylko po akceptacji (lub automatycznie poniżej progu)."""
    if state["wymaga_zatwierdzenia"] and state["decyzja_operatora"] != "zatwierdzono":
        return {"wynik_koncowy": f"ANULOWANO zwrot dla {state['id_zgloszenia']}."}

    tryb = "AUTO" if not state["wymaga_zatwierdzenia"] else "ZATWIERDZONO_HITL"
    return {
        "decyzja_operatora": state["decyzja_operatora"] or "auto",
        "wynik_koncowy": (
            f"WYKONANO ({tryb}): zwrot {state['kwota_zwrotu_pln']:.2f} PLN "
            f"dla {state['id_zgloszenia']}."
        ),
    }


def wybierz_sciezke_po_ocenie(stan: StanGrafuZgloszenia) -> str:
    return "zatwierdzenie_hitl" if stan["wymaga_zatwierdzenia"] else "wykonanie"


def utworz_trwaly_checkpointer_sqlite(sciezka_db: Path) -> tuple[SqliteSaver, sqlite3.Connection]:
    """Tworzy trwały checkpointer na dysku (w produkcji zamiennik 1:1 na AsyncPostgresSaver)."""
    conn = sqlite3.connect(str(sciezka_db), check_same_thread=False)
    saver = SqliteSaver(conn)
    saver.setup()
    return saver, conn


def zbuduj_graf_zwrotow(
    checkpointer: BaseCheckpointSaver[Any],
) -> CompiledStateGraph[StanGrafuZgloszenia, None, StanGrafuZgloszenia, StanGrafuZgloszenia]:
    """Kompiluje stanowy graf LangGraph ze wsparciem wielodniowych przerw i restartów serwera."""
    graf = StateGraph(StanGrafuZgloszenia)
    graf.add_node("ocena_ryzyka", wezel_oceny_ryzyka)
    graf.add_node("zatwierdzenie_hitl", wezel_zatwierdzenia_hitl)
    graf.add_node("wykonanie", wezel_wykonania)

    graf.add_edge(START, "ocena_ryzyka")
    graf.add_conditional_edges(
        "ocena_ryzyka",
        wybierz_sciezke_po_ocenie,
        {"zatwierdzenie_hitl": "zatwierdzenie_hitl", "wykonanie": "wykonanie"},
    )
    graf.add_edge("zatwierdzenie_hitl", "wykonanie")
    graf.add_edge("wykonanie", END)
    return graf.compile(checkpointer=checkpointer)
```

```python
# plik: 03-langgraph-i-pamiec/test_graf_i_sandbox.py
"""Testy grafu LangGraph z trwałym SqliteSaver (symulacja restartu serwera) i interrupt() HITL."""

from __future__ import annotations

from pathlib import Path

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command

from graf_i_sandbox import (
    StanGrafuZgloszenia,
    utworz_trwaly_checkpointer_sqlite,
    zbuduj_graf_zwrotow,
)


def test_langgraph_przezywa_restart_procesu_dzieki_sqlite_saver(tmp_path: Path) -> None:
    sciezka_db = tmp_path / "langgraph_checkpoints.db"
    konfig: RunnableConfig = {"configurable": {"thread_id": "watek-ord-500"}}
    wejscie: StanGrafuZgloszenia = {
        "id_zgloszenia": "ORD-500",
        "kwota_zwrotu_pln": 750.0,
        "wymaga_zatwierdzenia": False,
        "decyzja_operatora": None,
        "wynik_koncowy": "",
    }

    # Proces 1: startuje przed restartem, zatrzymuje się na interrupt() i zamyka połączenie DB
    saver1, conn1 = utworz_trwaly_checkpointer_sqlite(sciezka_db)
    try:
        graf1 = zbuduj_graf_zwrotow(saver1)
        pauza = graf1.invoke(wejscie, config=konfig)
        assert "__interrupt__" in pauza
        assert pauza["wynik_koncowy"] == ""
    finally:
        conn1.close()

    # Proces 2 (np. następnego dnia po restarcie kontenera): NOWA instancja grafu wznawia wątek!
    saver2, conn2 = utworz_trwaly_checkpointer_sqlite(sciezka_db)
    try:
        graf2 = zbuduj_graf_zwrotow(saver2)
        koniec = graf2.invoke(Command(resume=True), config=konfig)
        assert "WYKONANO (ZATWIERDZONO_HITL): zwrot 750.00 PLN" in koniec["wynik_koncowy"]
    finally:
        conn2.close()


def test_langgraph_odrzuca_zwrot_po_decyzji_false(tmp_path: Path) -> None:
    saver, conn = utworz_trwaly_checkpointer_sqlite(tmp_path / "reject.db")
    try:
        graf = zbuduj_graf_zwrotow(saver)
        konfig: RunnableConfig = {"configurable": {"thread_id": "watek-ord-502"}}
        wejscie: StanGrafuZgloszenia = {
            "id_zgloszenia": "ORD-502",
            "kwota_zwrotu_pln": 990.0,
            "wymaga_zatwierdzenia": False,
            "decyzja_operatora": None,
            "wynik_koncowy": "",
        }
        pauza = graf.invoke(wejscie, config=konfig)
        assert "__interrupt__" in pauza

        koniec = graf.invoke(Command(resume=False), config=konfig)
        assert koniec["wynik_koncowy"] == "ANULOWANO zwrot dla ORD-502."
    finally:
        conn.close()


def test_langgraph_mala_kwota_przechodzi_automatycznie_bez_pauzy() -> None:
    graf = zbuduj_graf_zwrotow(MemorySaver())
    konfig: RunnableConfig = {"configurable": {"thread_id": "watek-ord-501"}}
    wejscie: StanGrafuZgloszenia = {
        "id_zgloszenia": "ORD-501",
        "kwota_zwrotu_pln": 99.0,
        "wymaga_zatwierdzenia": False,
        "decyzja_operatora": None,
        "wynik_koncowy": "",
    }
    wynik = graf.invoke(wejscie, config=konfig)
    assert "__interrupt__" not in wynik
    assert "WYKONANO (AUTO): zwrot 99.00 PLN" in wynik["wynik_koncowy"]
```

### Jak czytać te trzy testy

- `test_langgraph_przezywa_restart_procesu_dzieki_sqlite_saver` jest testem kluczowym: po pauzie na `interrupt()` zamyka `conn1` (symulacja ubicia kontenera), a następnie podnosi całkiem nowy obiekt `graf2` na tym samym pliku SQLite i kończy wątek `watek-ord-500` decyzją `Command(resume=True)`.
- `test_langgraph_odrzuca_zwrot_po_decyzji_false` sprawdza ścieżkę odmowy operatora (`Command(resume=False)` → `ANULOWANO zwrot`), gwarantując, że odrzucenie nigdy nie przechodzi w wykonanie zwrotu.
- `test_langgraph_mala_kwota_przechodzi_automatycznie_bez_pauzy` weryfikuje szybką ścieżkę poniżej progu (`99.0 <= 200.0`) z lekkim `MemorySaver()`.

Wszystkie 3 testy przeszły na `langgraph==1.3.6` + `langgraph-checkpoint-sqlite==3.2.0` w `0.63s`, z zerem błędów `ruff` i `mypy --strict` (szczegóły w [dzienniku weryfikacji](weryfikacja/03-langgraph-pamiec-i-sandboxing.md)).

## Ćwiczenia

1. **Podmiana na `AsyncPostgresSaver`:** Jakie dokładnie 2 linie kodu zmienisz przy przejściu z lokalnego `SqliteSaver` na klaster `FastAPI` w Kubernetesie z `PostgreSQL` i dlaczego w klastrze z wieloma podami `SqliteSaver` byłby błędem architektonicznym?
2. **Idempotentność przy wznowieniu `interrupt()`:** Dlaczego kod przed wywołaniem `interrupt(...)` w węźle `LangGraph` nie powinien wykonywać efektów ubocznych (jak wysłanie e-maila czy obciążenie karty)?
3. **Bezpieczeństwo autoryzacji `thread_id` w API `FastAPI`:** Załóżmy, że endpoint `POST /approvals/{thread_id}` przyjmuje decyzję operatora. Co mogłoby pójść nie tak, gdybyś zaufał samemu `thread_id` bez powiązania go z tożsamością najemcy (`tenant_id`) i rolą zatwierdzającego?

<details>
<summary>Rozwiązania referencyjne</summary>

1. **Przejście na `AsyncPostgresSaver`:**
   - Zamiast `utworz_trwaly_checkpointer_sqlite` otwierasz w cyklu życia `FastAPI` (`lifespan`) pulę `async with AsyncPostgresSaver.from_conn_string(settings.database_url) as saver: await saver.setup()` i przekazujesz `saver` do `zbuduj_graf_zwrotow(saver)`. Sama definicja grafu i węzłów nie zmienia się ani o jedną linijkę.
   - W klastrze wielopodowym lokalny plik SQLite żyłby na dysku tylko jednego kontenera (a na współdzielonym NFS groziłby blokadami i uszkodzeniem bazy), więc żądanie wznowienia trafiające przez load balancer do drugiego podu nie znalazłoby checkpointu.
2. **Powtórne wejście w węzeł przy `Command(resume=...)`:**
   - W `LangGraph` wznowienie po `interrupt()` uruchamia dany węzeł ponownie od jego pierwszej linijki aż do wywołania `interrupt(...)`, gdzie podstawia wartość z `resume`. Dlatego wszelkie akcje zewnętrzne (np. wysłanie przelewu lub powiadomienia) zawsze umieszczamy **w osobnym węźle po `interrupt()`** lub zabezpieczamy kluczem idempotentności.
3. **Ochrona przed IDOR na `thread_id`:**
   - Bez weryfikacji właściciela wątku atakujący (lub zwykły użytkownik z innego działu/najemcy), znając lub zgadując `watek-ord-500`, mógłby wywołać `POST /approvals/watek-ord-500` i sam sobie zatwierdzić zwrot 750 PLN! W produkcji `thread_id` musi być niezgadywalnym identyfikatorem (UUIDv4), a endpoint musi sprawdzić w bazie, czy uwierzytelniony operator (z JWT/OIDC) ma rolę `approver` oraz należy do tego samego `tenant_id`, do którego należy wstrzymany wątek.

</details>

## Ściągawka

| Kryterium wyboru | `PydanticAI` | `LangGraph` |
| :--- | :--- | :--- |
| Najlepszy przypadek użycia | Pojedynczy typowany agent, szybkie wywołania narzędzi, DI | Wielokrokowe procesy stanowe, rozgałęzienia, wielodniowe HITL |
| Checkpointing i restart | Ręczne przekazywanie `message_history` | Wbudowane (`SqliteSaver` / `AsyncPostgresSaver`, `thread_id`) |
| Human-in-the-Loop | Własny warunek lub podział wywołań | Natywne `interrupt()` + `Command(resume=...)` |
| Time-travel debugging | Brak natywnego mechanizmu | Wbudowana historia checkpointów każdego *super-step* |
| Łączenie obu | **Tak** — węzły `LangGraph` często wywołują typowanych agentów `PydanticAI` | **Tak** — rekomendowany wzorzec produkcyjny |

## Podsumowanie

1. `LangGraph` uzupełnia `PydanticAI` tam, gdzie potrzebujesz jawnego, serializowalnego stanu grafu, deterministycznych krawędzi warunkowych i wielodniowych przerw **Human-in-the-Loop** realizowanych przez `interrupt()` i `Command(resume=...)`.
2. Wstrzykiwanie trwałego checkpointera (`SqliteSaver` lokalnie, `AsyncPostgresSaver` w klastrze) gwarantuje, że przerwany proces przeżywa restarty kontenerów bez utraty stanu.
3. Węzeł zawierający `interrupt()` jest przy wznowieniu uruchamiany od początku — dlatego nieidempotentne efekty uboczne zawsze wydzielaj do kolejnego węzła po zatwierdzeniu.
4. W [Module 10](../10-harness-multi-agent-pamiec-i-durable-execution/README.md) rozbudowujemy te fundamenty o **Harness Engineering**, orkiestrację wieloagentową, pamięć warstwową, **Durable Execution** i bezpieczny **sandboxing**.

---

**Poprzednia lekcja:** [2. Produkcyjny agent w `PydanticAI` (`RunContext`, DI, RBAC i testy za \$0)](02-agent-w-pydanticai.md) · **Następny moduł:** [Moduł 10: Harness Engineering, Multi-Agent, Pamięć Warstwowa, Durable Execution i Sandboxing](../10-harness-multi-agent-pamiec-i-durable-execution/README.md) · [Spis treści modułu](README.md) · [Spis treści serii](../README.md)
