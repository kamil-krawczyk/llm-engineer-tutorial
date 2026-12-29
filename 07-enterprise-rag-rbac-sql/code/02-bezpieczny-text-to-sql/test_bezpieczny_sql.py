# plik: 02-bezpieczny-text-to-sql/test_bezpieczny_sql.py
"""Testy bezpieczeństwa Text-to-SQL: ataki DDL/DML, podzapytania na tajne tabele i LIMIT."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from bezpieczny_sql import (
    BladBezpieczenstwaSQL,
    wykonaj_bezpieczny_select,
    zwaliduj_i_ogranicz_select,
)

DOZWOLONE = frozenset({"faktury"})


@pytest.fixture
def baza_analityczna(tmp_path: Path) -> Path:
    sciezka = tmp_path / "finanse.db"
    with sqlite3.connect(sciezka) as conn:
        conn.execute(
            "CREATE TABLE faktury (id INTEGER PRIMARY KEY, kwartal TEXT, kwota_pln REAL)"
        )
        conn.execute(
            "CREATE TABLE pracownicy_place (id INTEGER PRIMARY KEY, nazwisko TEXT, pensja REAL)"
        )
        conn.executemany(
            "INSERT INTO faktury (kwartal, kwota_pln) VALUES (?, ?)",
            [("Q3", 12500.0), ("Q3", 18000.0), ("Q3", 4200.0), ("Q4", 25000.0)],
        )
        conn.execute(
            "INSERT INTO pracownicy_place (nazwisko, pensja) VALUES ('Kowalski', 45000.0)"
        )
    return sciezka


def test_poprawny_select_agregujacy_dziala_i_dopisuje_limit(baza_analityczna: Path) -> None:
    sql = (
        "SELECT COUNT(*) AS ile, SUM(kwota_pln) AS suma "
        "FROM faktury WHERE kwartal = 'Q3' AND kwota_pln > 10000"
    )
    wynik = wykonaj_bezpieczny_select(
        baza_analityczna,
        sql,
        dozwolone_tabele=DOZWOLONE,
        max_wierszy=50,
    )
    assert "LIMIT 50" in wynik.zwalidowany_sql.upper()
    assert wynik.kolumny == ["ile", "suma"]
    assert wynik.wiersze == [(2, 30500.0)]


@pytest.mark.parametrize(
    "zlosliwy_sql",
    [
        "DROP TABLE faktury",
        "DELETE FROM faktury WHERE id = 1",
        "UPDATE faktury SET kwota_pln = 0",
        "SELECT * FROM faktury; DROP TABLE faktury",
        "SELECT * FROM pracownicy_place",
        "SELECT * FROM faktury WHERE id IN (SELECT id FROM pracownicy_place)",
        "SELECT name FROM sqlite_master WHERE type = 'table'",
        "PRAGMA table_info(pracownicy_place)",
    ],
)
def test_walidator_ast_blokuje_wszystkie_ataki_sql(zlosliwy_sql: str) -> None:
    with pytest.raises(BladBezpieczenstwaSQL):
        zwaliduj_i_ogranicz_select(zlosliwy_sql, dozwolone_tabele=DOZWOLONE)


def test_obcina_zbyt_duzy_limit_wierszy() -> None:
    zwalidowany = zwaliduj_i_ogranicz_select(
        "SELECT id FROM faktury LIMIT 999999",
        dozwolone_tabele=DOZWOLONE,
        max_wierszy=25,
    )
    assert "LIMIT 25" in zwalidowany.upper()
    assert "999999" not in zwalidowany
