# plik: 01-chunking-i-rrf/test_rag_pipeline.py
"""Testy hierarchicznego chunkingu, Contextual Retrieval, BM25 oraz fuzji RRF."""

from __future__ import annotations

import numpy as np
import pytest

from rag_pipeline import (
    IndeksBM25,
    podziel_markdown_parent_child,
    reciprocal_rank_fusion,
    szukaj_gesto_numpy,
)

PRZYKLADOWY_DOKUMENT = """# Regulamin Płatności B2B

## Limity i prowizje

Standardowy termin płatności wynosi 14 dni od daty wystawienia faktury.

| Plan | Limit zapytań/min | Prowizja |
| :--- | :--- | :--- |
| Pro | 600 | 0% |
| Enterprise | 5000 | 0% |

## Kody błędów API

Kod ERR_409_LOCK oznacza kolizję równoległego zapisu na tej samej fakturze.

Kod ERR_429_QUOTA oznacza przekroczenie dziennego limitu tokenów najemcy.
"""


def test_parent_child_zachowuje_tabele_w_calosci_i_dopisuje_kontekst() -> None:
    wynik = podziel_markdown_parent_child(
        PRZYKLADOWY_DOKUMENT,
        tytul_dokumentu="Regulamin B2B 2026",
        max_znakow_dziecka=140,
    )

    assert len(wynik.rodzice) == 2
    assert len(wynik.dzieci) >= 4

    chunki_tabelowe = [c for c in wynik.dzieci if "| Plan |" in c.tresc_surowa]
    assert len(chunki_tabelowe) == 1
    assert "| Enterprise | 5000 | 0% |" in chunki_tabelowe[0].tresc_surowa
    assert "Regulamin Płatności B2B > Limity i prowizje" in chunki_tabelowe[0].tresc_kontekstowa
    assert chunki_tabelowe[0].parent_id in wynik.rodzice


def test_hybryda_rrf_ratuje_wyszukiwanie_kodu_bledu_err_409_lock() -> None:
    korpus = {
        "doc_ogolny": "Ogólny opis błędów sieciowych i ponawiania połączeń w bramce płatności.",
        "doc_err409": "Kod ERR_409_LOCK oznacza kolizję równoległego zapisu na fakturze.",
        "doc_err429": "Kod ERR_429_QUOTA oznacza przekroczenie dziennego limitu tokenów.",
    }
    bm25 = IndeksBM25(korpus)
    ranking_bm25 = [doc_id for doc_id, _ in bm25.szukaj("Co oznacza ERR_409_LOCK?", top_k=3)]
    assert ranking_bm25[0] == "doc_err409"

    # Symulacja sytuacji typowej dla embeddingów: ogólny dokument wygrywa semantycznie nad kodem!
    wektory = {
        "doc_ogolny": np.array([0.95, 0.30], dtype=np.float32),
        "doc_err409": np.array([0.75, 0.65], dtype=np.float32),
        "doc_err429": np.array([0.72, 0.68], dtype=np.float32),
    }
    q_vec = np.array([0.92, 0.38], dtype=np.float32)
    ranking_dense = szukaj_gesto_numpy(q_vec, wektory, top_k=3)
    assert ranking_dense[0] == "doc_ogolny"

    # Fuzja RRF promuje dokument mocny w BM25 i obecny wysoko w Dense -> doc_err409 wygrywa!
    fuzja = reciprocal_rank_fusion([ranking_dense, ranking_bm25], k=60)
    assert fuzja[0][0] == "doc_err409"
    # Ręczne sprawdzenie matematyki RRF: pozycja 2 w dense (1/62) + pozycja 1 w bm25 (1/61)
    assert fuzja[0][1] == pytest.approx(1.0 / 62.0 + 1.0 / 61.0)
