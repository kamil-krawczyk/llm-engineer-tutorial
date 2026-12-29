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
