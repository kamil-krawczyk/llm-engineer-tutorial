# plik: 02-bezpieczny-text-to-sql/bezpieczny_sql.py
"""Bezpieczny silnik Text-to-SQL: walidator AST (sqlglot) + wymuszenie LIMIT + SQLite read-only."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path

import sqlglot
from sqlglot import exp


class BladBezpieczenstwaSQL(PermissionError):
    """Wygenerowane zapytanie SQL narusza politykę read-only lub dozwolonych tabel."""


@dataclass(frozen=True, slots=True)
class WynikZapytaniaSQL:
    zwalidowany_sql: str
    kolumny: list[str]
    wiersze: list[tuple[object, ...]]


def zwaliduj_i_ogranicz_select(
    surowy_sql: str,
    *,
    dozwolone_tabele: frozenset[str],
    max_wierszy: int = 100,
    dialekt: str = "sqlite",
) -> str:
    """Parsuje SQL do drzewa AST (sqlglot) i przepuszcza wyłącznie bezpieczne `SELECT`.

    Odrzuca:
    - wielokrotne instrukcje (np. `SELECT 1; DROP TABLE ...`),
    - wszelkie operacje spoza czystego SELECT (INSERT/UPDATE/DELETE/DROP/ALTER/PRAGMA/ATTACH),
    - odwołania do tabel spoza białej listy (w tym CTE/podzapytań sięgających po tajne tabele),
    - oraz automatycznie wymusza górny limit wierszy `LIMIT`.
    """
    try:
        wyrazenia = sqlglot.parse(surowy_sql, read=dialekt)
    except sqlglot.errors.ParseError as err:
        raise BladBezpieczenstwaSQL(f"Niepoprawna składnia SQL: {err}") from err

    niepuste = [w for w in wyrazenia if w is not None]
    if len(niepuste) != 1:
        raise BladBezpieczenstwaSQL(
            f"Dozwolona jest dokładnie jedna instrukcja SQL, wykryto: {len(niepuste)}."
        )

    drzewo = niepuste[0]
    if not isinstance(drzewo, exp.Select):
        raise BladBezpieczenstwaSQL(
            f"Dozwolone jest wyłącznie zapytanie SELECT, otrzymano: {type(drzewo).__name__}."
        )

    # Sprawdzenie zakazanych węzłów mogących się ukryć wewnątrz CTE lub podzapytań
    zakazane_typy = (
        exp.Insert,
        exp.Update,
        exp.Delete,
        exp.Drop,
        exp.Alter,
        exp.Create,
        exp.Command,
    )
    for wezel in drzewo.walk():
        if isinstance(wezel, zakazane_typy):
            raise BladBezpieczenstwaSQL(f"Wykryto zakazaną operację w AST: {type(wezel).__name__}.")

    # Zbieramy nazwy CTE zdefiniowane w samym zapytaniu, żeby odróżnić je od fizycznych tabel
    nazwy_cte = {cte.alias_or_name.lower() for cte in drzewo.find_all(exp.CTE)}
    dozwolone_lower = {t.lower() for t in dozwolone_tabele}

    tabele_w_zapytaniu = {
        tbl.name.lower() for tbl in drzewo.find_all(exp.Table) if tbl.name
    } - nazwy_cte
    if not tabele_w_zapytaniu:
        raise BladBezpieczenstwaSQL("Zapytanie musi odwoływać się do co najmniej jednej tabeli.")

    niedozwolone = tabele_w_zapytaniu - dozwolone_lower
    if niedozwolone:
        raise BladBezpieczenstwaSQL(
            f"Brak uprawnień do tabel: {sorted(niedozwolone)}."
        )

    # Wymuszenie bezpiecznego LIMIT (jeśli brak lub przekracza max_wierszy)
    obecny_limit = drzewo.args.get("limit")
    if obecny_limit is None:
        drzewo = drzewo.limit(max_wierszy)
    else:
        wyrazenie_limitu = obecny_limit.expression
        if isinstance(wyrazenie_limitu, exp.Literal) and wyrazenie_limitu.is_int:
            if int(wyrazenie_limitu.this) > max_wierszy:
                drzewo = drzewo.limit(max_wierszy)
        else:
            drzewo = drzewo.limit(max_wierszy)

    return drzewo.sql(dialect=dialekt)


def wykonaj_bezpieczny_select(
    sciezka_bazy: Path,
    surowy_sql: str,
    *,
    dozwolone_tabele: frozenset[str],
    max_wierszy: int = 100,
) -> WynikZapytaniaSQL:
    """Łączy walidację AST z fizycznym trybem READ ONLY bazy SQLite (obrona w głąb)."""
    bezpieczny = zwaliduj_i_ogranicz_select(
        surowy_sql,
        dozwolone_tabele=dozwolone_tabele,
        max_wierszy=max_wierszy,
    )
    uri = f"file:{sciezka_bazy.resolve()}?mode=ro"
    with sqlite3.connect(uri, uri=True, timeout=2.0) as conn:
        conn.execute("PRAGMA query_only = ON;")
        kursor = conn.execute(bezpieczny)
        kolumny = [str(desc[0]) for desc in (kursor.description or [])]
        wiersze = [tuple(row) for row in kursor.fetchall()]
    return WynikZapytaniaSQL(zwalidowany_sql=bezpieczny, kolumny=kolumny, wiersze=wiersze)
