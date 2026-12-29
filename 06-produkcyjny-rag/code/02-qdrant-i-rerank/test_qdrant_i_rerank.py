# plik: 02-qdrant-i-rerank/test_qdrant_i_rerank.py
"""Testy prawdziwego QdrantClient (:memory:), indeksacji przyrostowej i Cohere Rerank."""

from __future__ import annotations

import httpx
import respx
from qdrant_client import QdrantClient

from qdrant_i_rerank import AdapterCohereRerank, IndeksPrzyrostowyQdrant, KandydatRAG


def test_indeks_qdrant_przyrostowy_pomija_niezmienione_i_obsluguje_usuwanie() -> None:
    klient = QdrantClient(":memory:")
    indeks = IndeksPrzyrostowyQdrant(klient, nazwa_kolekcji="baza_wiedzy", wymiar=3)

    # Pierwszy zapis -> True (zmiana)
    assert indeks.zindeksuj_jesli_zmieniony("dok-1", "Polityka zwrotów 14 dni", [1.0, 0.0, 0.0])
    # Identyczna treść -> False (pominięto zbędny koszt embeddingu/upsertu!)
    assert not indeks.zindeksuj_jesli_zmieniony("dok-1", "Polityka zwrotów 14 dni", [1.0, 0.0, 0.0])
    # Zmieniona treść -> True (aktualizacja w miejscu tego samego UUID)
    assert indeks.zindeksuj_jesli_zmieniony("dok-1", "Polityka zwrotów 30 dni", [1.0, 0.0, 0.0])
    assert indeks.zindeksuj_jesli_zmieniony("dok-2", "Cennik Enterprise", [0.0, 1.0, 0.0])

    wyniki = indeks.szukaj([0.98, 0.02, 0.0], limit=2)
    assert len(wyniki) == 2
    assert wyniki[0].doc_id == "dok-1"
    assert wyniki[0].tresc == "Polityka zwrotów 30 dni"

    # Usuwanie dokumentu musi natychmiast usunąć go z wyników wyszukiwania
    indeks.usun_dokument("dok-1")
    po_usunieciu = indeks.szukaj([1.0, 0.0, 0.0], limit=5)
    assert [w.doc_id for w in po_usunieciu] == ["dok-2"]


@respx.mock
async def test_adapter_cohere_rerank_przestawia_najtrafniejszy_dokument_na_1_miejsce() -> None:
    trasa = respx.post("https://api.cohere.com/v2/rerank").mock(
        return_value=httpx.Response(
            200,
            json={
                "id": "rerank-test",
                "results": [
                    {"index": 1, "relevance_score": 0.94},
                    {"index": 0, "relevance_score": 0.21},
                ],
            },
        )
    )

    kandydaci = [
        KandydatRAG(doc_id="ogolny", tresc="Regulamin ogólny usług.", score=0.81),
        KandydatRAG(doc_id="zwroty", tresc="Zwrot towaru w ciągu 30 dni.", score=0.74),
    ]
    async with httpx.AsyncClient() as http_client:
        reranker = AdapterCohereRerank(api_key="cohere-test", http_client=http_client)
        po_reranku = await reranker.rerankuj("Ile dni mam na zwrot?", kandydaci, top_n=2)

    assert trasa.call_count == 1
    assert [k.doc_id for k in po_reranku] == ["zwroty", "ogolny"]
    assert po_reranku[0].score == 0.94
