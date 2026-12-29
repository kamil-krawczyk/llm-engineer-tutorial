---
id: llm-eng-07-02
title: Hybryda RAG i bezpieczny Text-to-SQL (walidacja AST w sqlglot)
difficulty: Zaawansowany
section: Część III — Produkcyjny RAG
prerequisites:
  - 01-rbac-acl-prefiltering-i-weryfikacja-cytowan.md
---

# 2. Hybryda RAG + bezpieczny Text-to-SQL (walidacja AST w `sqlglot` i obrona w głąb)

## Informacje o module

- **Poziom trudności:** Zaawansowany.
- **Wymagania wstępne:** [Lekcja 1: RBAC/ACL i cytowania](01-rbac-acl-prefiltering-i-weryfikacja-cytowan.md) oraz podstawowa znajomość zapytań SQL (`SELECT`, `WHERE`, `GROUP BY`). Nie musisz znać kompilatorów ani `sqlglot` — budujemy walidator drzewa składniowego krok po kroku.
- **Cele nauki:** Po tej lekcji potrafisz:
  1. Rozpoznać granicę, za którą RAG przestaje działać (pytania agregujące, zliczające i przekrojowe typu *„ile faktur przekroczyło 10 000 zł w Q3 i jaka jest ich suma?”*) i skierować je do ścieżki **Text-to-SQL**.
  2. Wyjaśnić, dlaczego naiwne filtry oparte na regexach (`if "DROP" in sql`) są banalne do ominięcia i zastąpić je pełną **walidacją drzewa AST** w bibliotece `sqlglot` (tylko 1 instrukcja `SELECT`, zakaz DML/DDL, biała lista tabel obejmująca również podzapytania i CTE, automatyczne wymuszenie `LIMIT`).
  3. Zastosować **obronę w głąb** (*defense in depth*): połączyć walidator AST z fizycznym połączeniem **READ ONLY** (`?mode=ro` + `PRAGMA query_only = ON` w SQLite lub rolą `READ ONLY` + `statement_timeout` w PostgreSQL).

---

Wyobraź sobie użytkownika, który pyta firmowego asystenta: *„Ile faktur przekroczyło 10 000 zł w Q3 i jaka jest ich łączna suma?”*. Nawet najlepszy RAG świata z `Docling`, hybrydą RRF i rerankerem Cohere **poniesie tu całkowitą klęskę**. Dlaczego? Ponieważ wyszukiwarka RAG zwraca tylko `Top-5` lub `Top-10` fragmentów, podczas gdy w bazie za Q3 może być 1 400 faktur — a na dodatek modele językowe fatalnie sumują dziesiątki liczb zmiennoprzecinkowych. Do pytań o liczby, agregacje, trendy i filtrowanie po tabelach relacyjnych potrzebujesz **Text-to-SQL**: model tłumaczy pytanie na zapytanie `SELECT`, baza danych liczy wynik ze 100% precyzją w kilka milisekund, a model formułuje zwięzłą odpowiedź na podstawie prawdziwych liczb.

Pozwolenie modelowi LLM na generowanie kodu SQL uruchamianego na firmowej bazie danych to jednak jedno z najbardziej ryzykownych miejsc w architekturze AI. Jeśli model (albo złośliwy użytkownik przez Prompt Injection) wygeneruje `SELECT * FROM faktury; DROP TABLE faktury`, `SELECT * FROM pracownicy_place` albo `SELECT * FROM logi` zwracające 10 milionów wierszy (DoS pamięci!), naiwny kod wyłoży całą firmę. W tej lekcji zbudujemy pancerny strażnik Text-to-SQL oparty o prawdziwe parsowanie AST w **`sqlglot`**.

## 1. Kiedy RAG przegrywa z SQL i dlaczego regex nie zabezpiecza bazy

Najpierw jasna reguła routingu w architekturze Enterprise:
- **RAG (dokumenty):** pytania o tekst, zasady, definicje, wyjątki w umowach, procedury (*„Jaki jest termin płatności w umowie z firmą X?”*).
- **Text-to-SQL (baza relacyjna):** pytania o zliczanie (`COUNT`), sumy (`SUM`), średnie (`AVG`), rankingi (`ORDER BY ... LIMIT 10`) i porównania przedziałów czasowych (*„Którzy 5 klientów miało największy wzrost przychodu między Q2 a Q3?”*).

Dlaczego w zabezpieczaniu Text-to-SQL **nigdy** nie wolno polegać na prostych kontrolach tekstowych typu `if sql.upper().startswith("SELECT") and "DROP" not in sql.upper():`? Spójrz na cztery banalne sposoby ominięcia takiego regexu:
1. **Komentarze i białe znaki:** `/* komentarz */ SELECT ...` albo `DR/**/OP TABLE ...` mylą proste dopasowania prefiksów.
2. **Podzapytania na tajne tabele:** `SELECT * FROM faktury WHERE id IN (SELECT id FROM pracownicy_place)` zaczyna się od `SELECT`, używa dozwolonej tabeli `faktury`, nie zawiera ani jednego zakazanego słowa kluczowego — a mimo to wycieka dane z zastrzeżonej tabeli płac!
3. **Katalogi systemowe bazy:** `SELECT name FROM sqlite_master` albo `SELECT * FROM pg_shadow` to legalne `SELECT`, które zdradzają całą strukturę i konta bazy.
4. **Brak `LIMIT` (atak zasobów / OOM):** `SELECT * FROM faktury CROSS JOIN faktury` jest czystym `SELECT` po dozwolonej tabeli, ale potrafi zwrócić miliard wierszy i wysadzić pamięć serwera `FastAPI` w kilka sekund.

## 2. Walidator AST w `sqlglot` + fizyczna izolacja `READ ONLY`

Zamiast zgadywać intencję zapytania po tekście, parsujemy wygenerowany SQL do pełnego **abstrakcyjnego drzewa składniowego (AST)** za pomocą biblioteki **`sqlglot`** (produkcyjnego parsera i transpiler SQL wspierającego ponad 20 dialektów: PostgreSQL, SQLite, BigQuery, Snowflake, DuckDB).

```mermaid
flowchart LR
    Q["SQL wygenerowany przez LLM"] --> P["1. Parser AST sqlglot.parse()"]
    P -->|"więcej niż 1 instrukcja lub nie-SELECT"| X1["Odrzuć: BladBezpieczenstwaSQL"]
    P -->|"dokładnie 1 exp.Select"| T["2. Spacer po drzewie: zakaz DDL/DML + biała lista tabel (w tym podzapytania)"]
    T -->|"nieznana tabela np. pracownicy_place"| X2["Odrzuć: BladBezpieczenstwaSQL"]
    T -->|"wszystko legalne"| L["4. Wymuszenie LIMIT <= max_wierszy"]
    L --> DB["5. Wykonanie na połączeniu READ ONLY + timeout"]
```

Nasz walidator `zwaliduj_i_ogranicz_select` wymusza pięć niezależnych barier:
1. **Dokładnie jedna instrukcja (`len(niepuste) == 1`):** natychmiast ucina ataki *stacked queries* typu `SELECT * FROM faktury; DROP TABLE faktury`.
2. **Korzeń drzewa to wyłącznie `exp.Select` + spacer po całym poddrzewie (`drzewo.walk()`):** blokuje zarówno jawne `DROP`/`DELETE`/`UPDATE`/`PRAGMA`, jak i modyfikacje ukryte wewnątrz wyrażeń CTE (`WITH x AS (DELETE FROM ...)`).
3. **Biała lista tabel (`dozwolone_tabele`) ze sprawdzeniem każdego `exp.Table` w całym drzewie:** `drzewo.find_all(exp.Table)` wyciąga każdą tabelę niezależnie od tego, czy stoi w głównym `FROM`, w `JOIN`, w `UNION`, czy w głęboko zagnieżdżonym podzapytaniu `WHERE id IN (SELECT ... FROM pracownicy_place)` — świadomie odejmując lokalne aliasy `CTE` (`exp.CTE`), żeby nie blokować legalnych zapytań `WITH podsumowanie AS (...) SELECT * FROM podsumowanie`.
4. **Automatyczne dopisywanie i przycinanie `LIMIT`:** jeśli model nie podał `LIMIT` albo podał `LIMIT 999999`, walidator przepisuje drzewo AST i twardo narzuca `LIMIT max_wierszy` (np. `50` lub `100`).
5. **Obrona w głąb na poziomie samej bazy danych:** nawet gdyby kiedykolwiek wykryto lukę w parserze SQL, połączenie z bazą otwieramy w trybie fizycznie tylko do odczytu (`file:...?mode=ro` + `PRAGMA query_only = ON;` w SQLite, a w PostgreSQL dedykowany użytkownik bazy z uprawnieniem wyłącznie `GRANT SELECT ON faktury TO llm_readonly;` oraz `SET statement_timeout = '3000ms';`) i krótkim timeoutem!

Kiedy **nie** używać Text-to-SQL bezpośrednio na produkcyjnych tabelach? Gdy schemat bazy ma 200 zawiłych, źle nazwanych tabel ERP z ukrytą logiką biznesową (np. kolumna `status = 7` oznacza „anulowana przed księgowaniem”). Wtedy wystawiasz modelowi wyłącznie **2–5 czystych widoków analitycznych (`VIEW`)** z czytelnymi nazwami kolumn i wpisujesz na białą listę `dozwolone_tabele` wyłącznie te widoki — w PostgreSQL możesz dodatkowo włączyć na nich *Row-Level Security* per `tenant_id`, łącząc RBAC z Lekcji 1 z Text-to-SQL!

## 3. Kompletny kod, weryfikacja 8 ataków i test mutacyjny

Poniżej znajdują się kompletne pliki z katalogu `code/02-bezpieczny-text-to-sql/`.

```toml
# plik: 02-bezpieczny-text-to-sql/pyproject.toml
[project]
name = "m07-bezpieczny-text-to-sql"
version = "0.1.0"
description = "Moduł 7, Lekcja 2: bezpieczny Text-to-SQL z walidacją AST sqlglot i bazą read-only."
requires-python = ">=3.12"
dependencies = [
    "sqlglot>=26.0.0",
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
```

```python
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
```

Wszystkie 10 testów (w tym 8 wektorów ataku SQL) przeszło na `sqlglot==30.41.0` w `0.20s` z zerem błędów `ruff` i `mypy --strict`. W **teście mutacyjnym** wyłączyliśmy sprawdzanie białej listy tabel (`niedozwolone = set()`) — natychmiast padły 3 testy bezpieczeństwa (`pracownicy_place`, podzapytanie `IN (SELECT ... FROM pracownicy_place)` oraz `sqlite_master`), potwierdzając skuteczność kontroli AST (szczegóły w [dzienniku weryfikacji](weryfikacja/02-bezpieczny-text-to-sql-i-ast-sqlglot.md)).

> [!NOTE] [TODO: LIVE-API]
> Przepływ E2E generowania zapytań SQL z pytań w języku naturalnym po polsku na Claude / GPT / Gemini i uruchamiania ich przez `wykonaj_bezpieczny_select` został zapisany do Fazy 2 jako pozycja **`API-07-01`** w [TODO_LIVE_API.md](../TODO_LIVE_API.md) (szacowany koszt: ok. \$0,03).

## Ćwiczenia

1. **Wsparcie dla legalnych zapytań `UNION`:** W `zwaliduj_i_ogranicz_select` sprawdzamy `isinstance(drzewo, exp.Select)`. Co się stanie, jeśli model wygeneruje w pełni bezpieczne zapytanie z `UNION` (`SELECT id FROM faktury WHERE kwartal='Q3' UNION SELECT id FROM faktury WHERE kwartal='Q4'`)? Sprawdź w Pythonie, jaki typ węzła korzenia zwraca `sqlglot.parse` dla `UNION`, i rozszerz walidator o `exp.Union` bez otwierania żadnej luki bezpieczeństwa.
2. **Automatyczne wstrzykiwanie filtra `tenant_id` (multi-tenant SQL):** Załóżmy, że tabela `faktury` ma kolumnę `tenant_id`. Dlaczego w środowisku wielodostępowym **nie wolno** liczyć wyłącznie na to, że model LLM „pamięta o dopisaniu `WHERE tenant_id = 'acme'`”? Zaproponuj, jak wymusić izolację najemcy albo w PostgreSQL (**Row-Level Security** + `SET LOCAL app.tenant_id = ...`), albo przez przebudowę AST w `sqlglot`.
3. **Pętla samonaprawy błędu składniowego SQL:** Jeśli model wygeneruje nieistniejącą kolumnę (`OperationalError: no such column: kwota`), w ilu maksymalnie krokach pozwolisz mu poprawić SQL na podstawie błędu bazy — i których błędów (`BladBezpieczenstwaSQL`) **nigdy** nie wolno wysyłać do pętli ponawiania?

<details>
<summary>Rozwiązania referencyjne</summary>

1. **Obsługa `exp.Union`:**
   - Dla `SELECT ... UNION SELECT ...` korzeniem AST w `sqlglot` jest `exp.Union`, który dziedziczy po `exp.Query` (wspólna klasa bazowa dla `Select` i `Union`).
   - Możesz dopuścić `(exp.Select, exp.Union)` i w pętli `drzewo.walk()` nadal sprawdzać zakazane typy DML/DDL oraz białą listę tabel na wszystkich gałęziach unii.

2. **Twarda izolacja `tenant_id` w SQL:**
   - Model LLM może zostać zmanipulowany przez Prompt Injection do pominięcia lub zanegowania warunku `WHERE tenant_id = 'acme' OR 1=1`.
   - Najczystsze rozwiązanie w PostgreSQL to **Row-Level Security (RLS)**: przed wykonaniem zapytania otwierasz transakcję `READ ONLY`, ustawiasz zmienną sesyjną `SET LOCAL app.current_tenant = $1` (z tokenu JWT), a sam silnik Postgresa dokleja politykę `USING (tenant_id = current_setting('app.current_tenant'))` do każdego `SELECT`, nawet w zagnieżdżonych podzapytaniach.

3. **Pętla samonaprawy vs blokada bezpieczeństwa:**
   - Błędy schematu (`no such column`, błąd składni) wolno ponowić maksymalnie **1–2 razy**, oddając modelowi komunikat błędu wraz z prawdziwym `CREATE TABLE` dozwolonych widoków.
   - Błędy `BladBezpieczenstwaSQL` (próba `DROP`, `DELETE`, dostęp do `pracownicy_place`) przerywają natychmiast bez ponawiania i generują zdarzenie audytu bezpieczeństwa!

</details>

## Ściągawka

| Warstwa obrony Text-to-SQL | Co sprawdza | Przed czym chroni |
| :--- | :--- | :--- |
| `len(niepuste) == 1` | Liczba instrukcji w AST | *Stacked queries* (`SELECT 1; DROP TABLE ...`) |
| `isinstance(drzewo, exp.Select)` + `walk()` | Typ korzenia i wszystkich poddrzew | `DROP`, `DELETE`, `UPDATE`, `PRAGMA`, `ATTACH` |
| `find_all(exp.Table) - nazwy_cte` | Biała lista dozwolonych tabel/widoków | Wyciek z `pracownicy_place` i `sqlite_master` (nawet w podzapytaniach) |
| Wymuszenie `drzewo.limit(max_wierszy)` | Górny limit zwracanych wierszy | OOM serwera przy `LIMIT 999999` lub braku limitu |
| `?mode=ro` + `PRAGMA query_only` / rola Postgres `READ ONLY` | Fizyczne uprawnienia silnika DB | Obrona w głąb (*defense in depth*) |

## Podsumowanie

1. RAG nie służy do liczenia sum i statystyk na tysiącach wierszy — tam właściwym narzędziem jest **Text-to-SQL** działający na czystych widokach analitycznych.
2. Filtry tekstowe i regexy są bezsilne wobec podzapytań i katalogów systemowych; jedyną solidną warstwą w aplikacji jest pełna **walidacja AST w `sqlglot`** połączona z fizycznym połączeniem **READ ONLY** i twardym `LIMIT`.
3. Wszystkie 8 wektorów ataków SQL zostało zatrzymanych w testach na żywo, a test mutacyjny potwierdził ochronę przed wyciekiem tabel spoza białej listy — zamykając tym samym Część III (Produkcyjny i Enterprise RAG).

---

**Poprzednia lekcja:** [1. Document-level Security (RBAC/ACL pre-filtering) i weryfikacja cytowań przeciw halucynacjom](01-rbac-acl-prefiltering-i-weryfikacja-cytowan.md) · **Następna lekcja:** [3. Agentic RAG: iteracyjne wyszukiwanie, wybór źródła (RAG / Grep / SQL) i kryteria GraphRAG](03-agentic-rag-i-kiedy-graphrag.md) · [Spis treści modułu](README.md) · [Spis treści serii](../README.md)
