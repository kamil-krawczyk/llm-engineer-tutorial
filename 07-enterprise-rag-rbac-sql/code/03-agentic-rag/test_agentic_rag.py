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
