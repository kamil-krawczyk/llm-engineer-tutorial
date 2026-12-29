---
id: llm-eng-07-03
title: Agentic RAG (iteracyjne wyszukiwanie, wybór narzędzi) i kiedy wdrażać GraphRAG
difficulty: Zaawansowany
section: Część III — Produkcyjny i Enterprise RAG
prerequisites:
  - 02-bezpieczny-text-to-sql-i-ast-sqlglot.md
---

# 3. Agentic RAG: iteracyjne wyszukiwanie, wybór źródła (RAG / Grep / SQL) i kryteria GraphRAG

## Informacje o module

- **Poziom trudności:** Zaawansowany.
- **Wymagania wstępne:** [Lekcja 1: RBAC/ACL i cytowania](01-rbac-acl-prefiltering-i-weryfikacja-cytowan.md) oraz [Lekcja 2: Bezpieczny Text-to-SQL](02-bezpieczny-text-to-sql-i-ast-sqlglot.md).
- **Cele nauki:** Po tej lekcji potrafisz:
  1. Wskazać, kiedy klasyczny (jednokrokowy) RAG przestaje wystarczać i jak działa **Agentic RAG** z iteracyjnym planowaniem, wieloma narzędziami wyszukiwania (wektory/BM25, `grep` po kodzie, SQL) oraz kryterium wystarczalności dowodów.
  2. Zbudować deterministycznie testowalny silnik `SilnikAgenticRAG` z twardym budżetem kroków (`max_krokow`), deduplikacją dowodów i odmową odpowiedzi przy zbyt niskiej trafności źródeł.
  3. Podjąć dojrzałą decyzję architektoniczną **ADR**, kiedy wdrożenie **GraphRAG / Knowledge Graph** ma uzasadnienie ekonomiczne, a kiedy jest kosztownym over-engineeringiem.

---

W [Lekcji 1](01-rbac-acl-prefiltering-i-weryfikacja-cytowan.md) zbudowaliśmy deterministyczny potok Enterprise RAG (hybryda BM25 + wektory + Rerank + RBAC + cytowania), a w [Lekcji 2](02-bezpieczny-text-to-sql-i-ast-sqlglot.md) bezpieczny silnik Text-to-SQL z analizą AST (`sqlglot`). W codziennej pracy zespołu inżynierskiego lub finansowego użytkownicy rzadko jednak segregują swoje pytania według tego, w jakiej bazie danych leży odpowiedź. Zamiast tego pytają naturalnie:

> *„Ile kar SLA P0 grozi nam za Q3 i czy błąd `ERR_PAY_504` w bramce płatności ma z tym związek?”*

Rozłóżmy to jedno zdanie na trzy zupełnie różne klasy danych:
1. **Definicja kary umownej za SLA P0** leży w niestrukturalnym dokumencie PDF (umowa / załącznik SLA) → tutaj potrzebny jest **hybrydowy RAG**.
2. **Dokładna liczba incydentów P0 w trzecim kwartale** leży w relacyjnej tabeli `incidents` → próba policzenia wierszy przez RAG (embeddingi) skończyłaby się halucynacją; tu potrzebny jest **bezpieczny Text-to-SQL**.
3. **Znaczenie dokładnego symbolu `ERR_PAY_504`** leży w kodzie źródłowym lub konfiguracji proxy → embeddingi słabo radzą sobie z dokładnymi kodami błędów i identyfikatorami, tu wygrywa **exact search / `grep`**!

Jednokrokowy RAG (*retrieve top-5 → generate*) tutaj nieodwracalnie zawodzi, bo jedno zapytanie wektorowe nigdy nie wyciągnie naraz umowy SLA, agregacji SQL i definicji symbolu z repozytorium. Odpowiedzią na tego typu złożone pytania wieloźródłowe stał się **Agentic RAG**.

## 1. Statyczny RAG kontra Agentic RAG

W **statycznym RAG** potok ma sztywny kształt: `zapytanie → 1× retrieval → 1× generacja`. To powinno pozostać Twoim **domyślnym wyborem dla 70–80% prostych pytań faktograficznych**, ponieważ daje najniższą, przewidywalną latencję (1 wywołanie wyszukiwarki + 1 wywołanie LLM) i najniższy koszt tokenów.

**Agentic RAG** zamienia sztywny krok pobierania w kontrolowaną pętlę decyzyjną, która uruchamia się wtedy, gdy pytanie wymaga łączenia wielu źródeł, dekompozycji na podpytania albo iteracyjnego doprecyzowania zapytania (*query rewriting*):
1. **Dekompozycja i routing narzędzi (`KrokPlanuWyszukiwania`):** planer ocenia, czego jeszcze brakuje do pełnej odpowiedzi, i wybiera konkretne narzędzie (`szukaj_rag`, `szukaj_kod_grep`, `zapytaj_sql`) z dedykowanym, wąskim zapytaniem.
2. **Deduplikacja i scalanie dowodów:** po każdym kroku nowe dowody trafiają do słownika `zebrane[id_dowodu]`, przy czym jeśli ten sam dokument wróci w kolejnym kroku z wyższym wynikiem trafności, nadpisujemy go lepszym wynikiem. Dzięki temu unikasz zaśmiecania kontekstu syntezy powtórzonymi fragmentami.
3. **Deterministyczna bramka wystarczalności dowodów (*Evidence Sufficiency*):** nawet jeśli model LLM uzna, że jest gotowy odpowiedzieć (`akcja == "odpowiedz"`), kod w Pythonie sprawdza twardo, czy w `zebrane` istnieje co najmniej jeden dowód z `trafnosc >= min_trafnosc_dowodu`. Gdy wszystkie odnalezione dokumenty to szum (np. trafność `0.20`), silnik **wymusza odmowę `insufficient_evidence`** — model nie dostaje nawet szansy na zhalucynowanie odpowiedzi!
4. **Twardy bezpiecznik iteracji (`max_krokow`):** bez twardego sufitu kroków (typowo `3–5`) Agentic RAG przy nieistniejącym fakcie potrafi zapętlić się w 15 kolejnych wyszukiwaniach, mnożąc koszty i latencję dziesięciokrotnie.

```mermaid
flowchart TD
    Q["Złożone pytanie użytkownika"] --> P["Planer Agentic RAG (krok <= max_krokow)"]
    P -->|"szukaj_rag"| R["Enterprise RAG (RBAC + RRF + Rerank)"]
    P -->|"szukaj_kod_grep"| G["Exact Lookup / Grep po kodzie i logach"]
    P -->|"zapytaj_sql"| S["Bezpieczny Text-to-SQL (sqlglot AST)"]
    R --> E["Magazyn zdeduplikowanych dowodów"]
    G --> E
    S --> E
    E -->|"kolejny krok"| P
    P -->|"odpowiedz"| V{"Dowody >= min_trafnosc?"}
    V -->|"tak"| OK["Synteza odpowiedzi z twardymi cytowaniami"]
    V -->|"nie"| NO["Odmowa: insufficient_evidence"]
```

### Praktyczna pułapka produkcyjna: opóźnienie i koszty Agentic RAG
Każda dodatkowa iteracja w Agentic RAG to kolejne wywołanie planera LLM + kolejne zapytanie do indeksu — 3 kroki planowania + 1 krok syntezy mogą podnieść latencję z 1,5 s do 6–8 s. W produkcji ograniczasz ten koszt na trzy sposoby:
- prosty klasyfikator/router na wejściu kieruje proste pytania prosto do szybkiego statycznego RAG, a pętlę Agentic RAG odpala tylko dla pytań złożonych,
- planer pracuje na szybkim, tanim modelu (np. `Claude Haiku` / `Gemini Flash` / `GPT-4.1-mini`) ze zwięzłym schematem `KrokPlanuWyszukiwania`, a pełny model Frontier używany jest dopiero na etapie końcowej syntezy,
- w pętli blokujesz powtarzanie identycznych zapytań `(akcja, zapytanie)` (Ćwiczenie 1) oraz pilnujesz, żeby `tenant_id` i `role` były wstrzyknięte do `IndeksDowodow` **poza** kontekstem modelu.

## 2. Kiedy GraphRAG naprawdę ma sens, a kiedy przepala budżet (ADR)

Na niemal każdej rozmowie na stanowisko Senior AI Engineer pada pytanie: **„Czy powinniśmy wdrożyć GraphRAG zamiast zwykłego RAG?”**. Wielu kandydatów odpowiada bezrefleksyjnie „tak, bo grafy wiedzy są mądrzejsze”. Dojrzały inżynier patrzy jednak na **koszt indeksacji, zmienność korpusu i rozkład pytań**.

Jak działa pełny **GraphRAG** (np. architektura Microsoft GraphRAG)? Podczas indeksacji przepuszcza każdy chunk każdego dokumentu przez LLM, aby wyekstrahować trójki `(encja, relacja, encja)`, scala duplikaty encji (*entity resolution*), uruchamia algorytm detekcji społeczności (np. Leiden) i generuje hierarchiczne podsumowania dla każdego poziomu grafu. To daje imponujące wyniki przy pytaniach globalnych, ale niesie **ogromny koszt ukryty**:
- indeksacja 10 000 dokumentów potrafi zużyć **dziesiątki lub setki milionów tokenów LLM**,
- przy częstych edycjach dokumentów (> 500 zmian dziennie, jak Jira, Slack czy żywe wiki) koszty inkrementalnej przebudowy grafu i społeczności stają się nie do utrzymania.

Stąd prosta, obronna na każdej rozmowie **heurystyka ADR (`czy_warto_wdrazac_graphrag`)**:
- **Warto rozważyć GraphRAG (jako warstwę dodatkową nad hybrydą BM25 + wektory):** gdy korpus jest duży (`>= 1 000` dokumentów) i **stosunkowo stabilny** (archiwum prawne, raporty *due diligence*, literatura medyczna/patentowa, dokumentacja śledcza), a co najmniej **25–30% pytań** stanowią pytania **wieloskokowe** (*multi-hop*: *„które spółki zależne dostawcy X dzielą członków zarządu z podmiotem Y?”*) albo **globalne po całym korpusie** (*„jakie 5 głównych ryzyk regulacyjnych przewija się przez wszystkie 2 000 umów?”*).
- **NIE wdrażaj GraphRAG (wybierz hybrydowy RAG + Reranker + Agentic RAG):** gdy korpus zmienia się dynamicznie każdego dnia albo większość pytań dotyczy konkretnych, lokalnych faktów (procedura zwrotu, błąd w kodzie, dane z jednej umowy).

## 3. Kompletny kod, testy i weryfikacja

Poniższy pakiet `03-agentic-rag` oddziela logikę orkiestracji (`SilnikAgenticRAG`) od konkretnego modelu LLM i baz przez dwa protokoły (`PlanerAgenticRAG` oraz `IndeksDowodow`). Dzięki temu możemy deterministycznie przetestować cztery kluczowe scenariusze: łączenie RAG + SQL, twardą odmowę przy słabych dowodach (`trafnosc < 0.55`), zatrzymanie nieskończonej pętli limitem `max_krokow` oraz heurystykę ADR dla GraphRAG:

```toml
# plik: 03-agentic-rag/pyproject.toml
[project]
name = "m07-agentic-rag"
version = "0.1.0"
description = "Moduł 7, Lekcja 3: Agentic RAG (iteracyjne wyszukiwanie, wybór strategii RAG/SQL/Grep i kryterium wystarczalności)."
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
# plik: 03-agentic-rag/agentic_rag.py
"""Agentic RAG: iteracyjna dekompozycja zapytań, wybór narzędzia (RAG/SQL/Grep) i limit kroków."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field


class KrokPlanuWyszukiwania(BaseModel):
    """Strukturalna decyzja planera: jakie źródło odpytać lub czy dowody wystarczą."""

    model_config = ConfigDict(extra="forbid")

    akcja: Literal["szukaj_rag", "szukaj_kod_grep", "zapytaj_sql", "odpowiedz"]
    zapytanie: str = Field(min_length=1)
    uzasadnienie: str = Field(min_length=3)


@dataclass(frozen=True, slots=True)
class DowodZrodlowy:
    zrodlo: Literal["rag", "grep", "sql"]
    id_dowodu: str
    tresc: str
    trafnosc: float


class PlanerAgenticRAG(Protocol):
    """Interfejs modelu decydującego o kolejnym kroku wyszukiwania (w testach deterministyczny)."""

    def zaplanuj_krok(
        self,
        pytanie_uzytkownika: str,
        zebrane_dowody: list[DowodZrodlowy],
    ) -> KrokPlanuWyszukiwania: ...


class IndeksDowodow(Protocol):
    def szukaj_rag(self, zapytanie: str) -> list[DowodZrodlowy]: ...
    def szukaj_grep(self, wzorzec: str) -> list[DowodZrodlowy]: ...
    def wykonaj_sql(self, zapytanie_opisowe: str) -> list[DowodZrodlowy]: ...


@dataclass(slots=True)
class RaportAgenticRAG:
    status: Literal["answered", "insufficient_evidence", "max_steps_reached"]
    odpowiedz: str
    cytowania: list[str]
    kroki_wykonane: int
    sciezka_narzedzi: list[str] = field(default_factory=list)


class SilnikAgenticRAG:
    """Pętla Agentic RAG z twardym budżetem iteracji, deduplikacją dowodów i odmową bez źródeł."""

    def __init__(
        self,
        indeks: IndeksDowodow,
        *,
        max_krokow: int = 4,
        min_trafnosc_dowodu: float = 0.55,
    ) -> None:
        self._indeks = indeks
        self._max_krokow = max_krokow
        self._min_trafnosc = min_trafnosc_dowodu

    def odpowiedz(self, pytanie: str, planer: PlanerAgenticRAG) -> RaportAgenticRAG:
        zebrane: dict[str, DowodZrodlowy] = {}
        sciezka: list[str] = []

        for krok_nr in range(1, self._max_krokow + 1):
            plan = planer.zaplanuj_krok(pytanie, list(zebrane.values()))
            sciezka.append(f"{plan.akcja}:{plan.zapytanie}")

            if plan.akcja == "odpowiedz":
                mocne = [d for d in zebrane.values() if d.trafnosc >= self._min_trafnosc]
                if not mocne:
                    return RaportAgenticRAG(
                        status="insufficient_evidence",
                        odpowiedz="Brak wystarczających dowodów w dostępnych źródłach.",
                        cytowania=[],
                        kroki_wykonane=krok_nr,
                        sciezka_narzedzi=sciezka,
                    )
                cytowania = sorted(d.id_dowodu for d in mocne)
                streszczenie = " | ".join(f"[{d.id_dowodu}] {d.tresc}" for d in mocne)
                return RaportAgenticRAG(
                    status="answered",
                    odpowiedz=f"Synteza na podstawie {len(mocne)} źródeł: {streszczenie}",
                    cytowania=cytowania,
                    kroki_wykonane=krok_nr,
                    sciezka_narzedzi=sciezka,
                )

            if plan.akcja == "szukaj_rag":
                wyniki = self._indeks.szukaj_rag(plan.zapytanie)
            elif plan.akcja == "szukaj_kod_grep":
                wyniki = self._indeks.szukaj_grep(plan.zapytanie)
            else:
                wyniki = self._indeks.wykonaj_sql(plan.zapytanie)

            for dowod in wyniki:
                poprzedni = zebrane.get(dowod.id_dowodu)
                if poprzedni is None or dowod.trafnosc > poprzedni.trafnosc:
                    zebrane[dowod.id_dowodu] = dowod

        return RaportAgenticRAG(
            status="max_steps_reached",
            odpowiedz="Osiągnięto limit kroków wyszukiwania — zwrócono częściowe dowody.",
            cytowania=sorted(
                d.id_dowodu for d in zebrane.values() if d.trafnosc >= self._min_trafnosc
            ),
            kroki_wykonane=self._max_krokow,
            sciezka_narzedzi=sciezka,
        )


def czy_warto_wdrazac_graphrag(
    *,
    liczba_dokumentow: int,
    pytania_wieloskokowe_procent: float,
    pytania_globalne_caly_korpus_procent: float,
    czestotliwosc_zmian_dziennie: int,
) -> tuple[bool, str]:
    """Deterministyczna heurystyka ADR: kiedy GraphRAG zwraca koszt indeksacji encji."""
    if czestotliwosc_zmian_dziennie > 500:
        return (
            False,
            "Zbyt wysoka zmienność korpusu (>500 zmian/dzień): koszt przebudowy grafu encji "
            "przekracza zysk — wybierz hybrydowy RAG + Agentic RAG.",
        )
    if (
        liczba_dokumentow >= 1_000
        and (pytania_wieloskokowe_procent >= 30.0 or pytania_globalne_caly_korpus_procent >= 25.0)
    ):
        return (
            True,
            "Wysoki udział pytań wieloskokowych/globalnych przy stabilnym korpusie — "
            "rozważ GraphRAG jako warstwę uzupełniającą nad hybrydą BM25 + wektory.",
        )
    return (
        False,
        "Standardowe zapytania lokalne/faktograficzne: hybrydowy RAG + Reranker + Agentic RAG "
        "jest prostszy, tańszy i łatwiejszy w utrzymaniu niż GraphRAG.",
    )
```

```python
# plik: 03-agentic-rag/test_agentic_rag.py
"""Testy silnika Agentic RAG: wielokrokowe wyszukiwanie, odmowa bez dowodów i kryteria GraphRAG."""

from __future__ import annotations

from agentic_rag import (
    DowodZrodlowy,
    KrokPlanuWyszukiwania,
    SilnikAgenticRAG,
    czy_warto_wdrazac_graphrag,
)


class LokalnyIndeksWielozrodlowy:
    def szukaj_rag(self, zapytanie: str) -> list[DowodZrodlowy]:
        if "sla" in zapytanie.lower():
            return [
                DowodZrodlowy(
                    zrodlo="rag",
                    id_dowodu="DOC-SLA-01",
                    tresc="Kara za przekroczenie SLA P0 wynosi 5% abonamentu miesięcznego.",
                    trafnosc=0.92,
                )
            ]
        return [
            DowodZrodlowy(
                zrodlo="rag",
                id_dowodu="DOC-SZUM-99",
                tresc="Ogólna notatka o polityce biurowej.",
                trafnosc=0.20,
            )
        ]

    def szukaj_grep(self, wzorzec: str) -> list[DowodZrodlowy]:
        if "ERR_PAY_504" in wzorzec:
            return [
                DowodZrodlowy(
                    zrodlo="grep",
                    id_dowodu="CODE-PAY-42",
                    tresc="ERR_PAY_504 oznacza timeout bramki po 15s (retry=3).",
                    trafnosc=0.98,
                )
            ]
        return []

    def wykonaj_sql(self, zapytanie_opisowe: str) -> list[DowodZrodlowy]:
        if "q3" in zapytanie_opisowe.lower():
            return [
                DowodZrodlowy(
                    zrodlo="sql",
                    id_dowodu="SQL-INC-Q3",
                    tresc="Liczba incydentów P0 w Q3: 3.",
                    trafnosc=0.99,
                )
            ]
        return []


class PlanerWielozrodlowy:
    def zaplanuj_krok(
        self,
        pytanie_uzytkownika: str,
        zebrane_dowody: list[DowodZrodlowy],
    ) -> KrokPlanuWyszukiwania:
        ids = {d.id_dowodu for d in zebrane_dowody}
        if "DOC-SLA-01" not in ids:
            return KrokPlanuWyszukiwania(
                akcja="szukaj_rag",
                zapytanie="polityka kar SLA P0",
                uzasadnienie="Najpierw pobieram regułę kary z dokumentów SLA.",
            )
        if "SQL-INC-Q3" not in ids:
            return KrokPlanuWyszukiwania(
                akcja="zapytaj_sql",
                zapytanie="liczba incydentow P0 w Q3",
                uzasadnienie="Potrzebuję dokładnej liczby incydentów z bazy SQL.",
            )
        return KrokPlanuWyszukiwania(
            akcja="odpowiedz",
            zapytanie="gotowe",
            uzasadnienie="Mam zarówno regułę SLA, jak i liczbę incydentów z Q3.",
        )


class PlanerBezDowodow:
    def zaplanuj_krok(
        self,
        pytanie_uzytkownika: str,
        zebrane_dowody: list[DowodZrodlowy],
    ) -> KrokPlanuWyszukiwania:
        if not zebrane_dowody:
            return KrokPlanuWyszukiwania(
                akcja="szukaj_rag",
                zapytanie="nieistniejacy temat XYZ",
                uzasadnienie="Szukam dokumentu w bazie wiedzy.",
            )
        return KrokPlanuWyszukiwania(
            akcja="odpowiedz",
            zapytanie="proba odpowiedzi",
            uzasadnienie="Próbuję odpowiedzieć mimo niskiej trafności.",
        )


class PlanerPetlaNieskonczona:
    def zaplanuj_krok(
        self,
        pytanie_uzytkownika: str,
        zebrane_dowody: list[DowodZrodlowy],
    ) -> KrokPlanuWyszukiwania:
        return KrokPlanuWyszukiwania(
            akcja="szukaj_kod_grep",
            zapytanie="ERR_PAY_504",
            uzasadnienie="Powtarzam wyszukiwanie w pętli.",
        )


def test_agentic_rag_laczy_dokumenty_rag_i_agregacje_sql() -> None:
    silnik = SilnikAgenticRAG(LokalnyIndeksWielozrodlowy(), max_krokow=4)
    raport = silnik.odpowiedz(
        "Ile kar SLA P0 grozi nam za Q3?",
        PlanerWielozrodlowy(),
    )
    assert raport.status == "answered"
    assert raport.cytowania == ["DOC-SLA-01", "SQL-INC-Q3"]
    assert raport.kroki_wykonane == 3


def test_agentic_rag_odmawia_gdy_trafnosc_ponizej_progu() -> None:
    silnik = SilnikAgenticRAG(LokalnyIndeksWielozrodlowy(), min_trafnosc_dowodu=0.55)
    raport = silnik.odpowiedz("Jaki jest numer konta prezesa?", PlanerBezDowodow())
    assert raport.status == "insufficient_evidence"
    assert raport.cytowania == []


def test_agentic_rag_zatrzymuje_nieskonczona_petle_limitem_krokow() -> None:
    silnik = SilnikAgenticRAG(LokalnyIndeksWielozrodlowy(), max_krokow=2)
    raport = silnik.odpowiedz("Co robi ERR_PAY_504?", PlanerPetlaNieskonczona())
    assert raport.status == "max_steps_reached"
    assert raport.kroki_wykonane == 2
    assert raport.cytowania == ["CODE-PAY-42"]


def test_heurystyka_graphrag_odrzuca_wysoka_zmiennosc_i_akceptuje_wieloskokowe() -> None:
    ok_zmienne, _ = czy_warto_wdrazac_graphrag(
        liczba_dokumentow=5000,
        pytania_wieloskokowe_procent=45.0,
        pytania_globalne_caly_korpus_procent=30.0,
        czestotliwosc_zmian_dziennie=1200,
    )
    assert ok_zmienne is False

    ok_graf, _ = czy_warto_wdrazac_graphrag(
        liczba_dokumentow=5000,
        pytania_wieloskokowe_procent=40.0,
        pytania_globalne_caly_korpus_procent=15.0,
        czestotliwosc_zmian_dziennie=20,
    )
    assert ok_graf is True
```

### Co dokładnie weryfikują cztery testy powyżej

- `test_agentic_rag_laczy_dokumenty_rag_i_agregacje_sql` pokazuje 3-krokowy przebieg: pobranie umowy SLA z RAG → pobranie liczby incydentów Q3 z SQL → synteza z oboma twardymi cytowaniami `["DOC-SLA-01", "SQL-INC-Q3"]`.
- `test_agentic_rag_odmawia_gdy_trafnosc_ponizej_progu` udowadnia, że mimo iż planer zażądał akcji `"odpowiedz"`, szumowy dokument o trafności `0.20 < 0.55` zostaje odrzucony ze statusem `insufficient_evidence`.
- `test_agentic_rag_zatrzymuje_nieskonczona_petle_limitem_krokow` sprawdza bezpiecznik `max_krokow=2` na złośliwym/zapętlonym planerze.
- `test_heurystyka_graphrag_odrzuca_wysoka_zmiennosc_i_akceptuje_wieloskokowe` potwierdza oba ramiona decyzji ADR dla GraphRAG.

Szczegóły uruchomienia (`uv`, `ruff`, `mypy --strict`, `pytest`, test mutacyjny) znajdują się w [dzienniku weryfikacji](weryfikacja/03-agentic-rag-i-kiedy-graphrag.md).

## Ćwiczenia

1. **Wykrywanie duplikatu zapytania w pętli Agentic RAG:** Rozszerz `SilnikAgenticRAG` o zbiór już wykonanych par `(plan.akcja, plan.zapytanie.lower())`. Jeśli planer powtórzy identyczne zapytanie (klasyczny objaw utknięcia modelu), przerwij pętlę wcześniej i zwróć stan `max_steps_reached` bez marnowania pozostałych kroków.
2. **RBAC w Agentic RAG:** Gdzie w architekturze Agentic RAG należy przekazać `tenant_id` i `role` użytkownika, aby żadne z trzech narzędzi (`szukaj_rag`, `szukaj_grep`, `wykonaj_sql`) nie mogło zwrócić cudzych danych?
3. **Równoległe podpytania (*Parallel Sub-Queries*):** W przykładzie z pytaniem o SLA i błąd `ERR_PAY_504` dwa podzapytania (`szukaj_rag` i `szukaj_kod_grep`) są od siebie niezależne. Jak przerobiłbyś kontrakt `KrokPlanuWyszukiwania`, aby planer mógł zlecić oba wyszukiwania równocześnie w `asyncio.gather`?

<details>
<summary>Rozwiązania referencyjne</summary>

1. **Wykrywanie pętli identycznych zapytań:**
   - Utrzymuj `wykonane: set[tuple[str, str]] = set()`. Przed wywołaniem indeksu sprawdź `klucz = (plan.akcja, plan.zapytanie.strip().lower())`; jeśli `klucz in wykonane`, natychmiast przerwij `break` i zwróć raport z częściowymi dowodami.
2. **Propagacja RBAC poza kontekstem LLM:**
   - `tenant_id` i `role` muszą zostać wstrzyknięte przy tworzeniu instancji `IndeksDowodow` (z zweryfikowanego tokenu JWT żądania HTTP — analogicznie do `RunContext[Deps]` w `PydanticAI` z Modułu 9). Model LLM formułuje wyłącznie treść zapytania, nigdy nie wybiera `tenant_id` ani listy ról.
3. **Planer emitujący listę niezależnych wywołań:**
   - Zamiast pojedynczego obiektu `KrokPlanuWyszukiwania`, planer zwraca obiekt `PlanIteracji(gotowy_do_odpowiedzi: bool, zapytania: list[KrokPlanuWyszukiwania])` (maksymalnie np. 3 zapytania na iterację). Silnik wykonuje całą listę równolegle przez `await asyncio.gather(...)`, skracając czas wyszukiwania 3 niezależnych źródeł z `3 × T` do `max(T)`.

</details>

## Ściągawka

| Wzorzec | Kiedy wybrać | Ryzyko / koszt |
| :--- | :--- | :--- |
| **Statyczny Hybrydowy RAG** | 70–80% prostych pytań faktograficznych | Najniższa latencja (1× retrieval + 1× LLM) |
| **Agentic RAG** | Pytania wieloźródłowe (dokumenty + SQL + grep w kodzie) i wielokrokowe | Wyższy koszt i latencja — wymaga `max_krokow`, deduplikacji i progu trafności |
| **GraphRAG** | Duży (`>= 1k`), stabilny korpus + >25–30% pytań wieloskokowych lub globalnych | Bardzo wysoki koszt indeksacji LLM i przebudowy przy częstych edycjach |

## Podsumowanie

1. **Agentic RAG** pozwala łączyć wyszukiwanie wektorowe/BM25, dokładne wyszukiwanie w kodzie (`grep`) i zapytania analityczne SQL w jednej kontrolowanej pętli, zachowując statyczny RAG jako szybką ścieżkę domyślną.
2. Deterministyczne bezpieczniki (`max_krokow`, próg `min_trafnosc_dowodu`, deduplikacja dowodów i wstrzykiwanie RBAC poza kontekstem LLM) chronią system przed halucynacjami i niekontrolowanym spalaniem tokenów.
3. **GraphRAG** warto wdrażać wyłącznie jako warstwę uzupełniającą tam, gdzie pytania globalne lub wieloskokowe dominują nad pytaniami lokalnymi, a korpus nie zmienia się setki razy dziennie.

---

**Poprzednia lekcja:** [2. Hybryda RAG + bezpieczny Text-to-SQL (walidacja AST w `sqlglot` i obrona w głąb)](02-bezpieczny-text-to-sql-i-ast-sqlglot.md) · **Następny moduł:** [Moduł 8: Wzorce Agentowe vs Deterministyczne Workflow, Tool Use i Human-in-the-Loop](../08-wzorce-agentowe-i-tool-use/README.md) · [Spis treści modułu](README.md) · [Spis treści serii](../README.md)
