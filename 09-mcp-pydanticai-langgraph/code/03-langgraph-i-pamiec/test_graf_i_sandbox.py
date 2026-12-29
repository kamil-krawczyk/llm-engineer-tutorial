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
