# plik: 02-qdrant-i-rerank/qdrant_i_rerank.py
"""Indeks przyrostowy Qdrant (SHA-256) oraz dwustopniowy Reranker (lokalny + Cohere API)."""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass
from typing import Protocol

import httpx
from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    FieldCondition,
    Filter,
    MatchValue,
    PointStruct,
    VectorParams,
)


@dataclass(frozen=True, slots=True)
class KandydatRAG:
    doc_id: str
    tresc: str
    score: float


class Reranker(Protocol):
    """Jednolity kontrakt rerankera (Cross-Encoder lokalny lub Cohere Rerank API)."""

    async def rerankuj(
        self, zapytanie: str, kandydaci: list[KandydatRAG], top_n: int
    ) -> list[KandydatRAG]: ...


class IndeksPrzyrostowyQdrant:
    """Baza wektorowa Qdrant z idempotentną indeksacją przyrostową opartą na SHA-256."""

    def __init__(self, client: QdrantClient, nazwa_kolekcji: str, wymiar: int) -> None:
        self._client = client
        self._kolekcja = nazwa_kolekcji
        self._wymiar = wymiar
        self._hashe_dokumentow: dict[str, str] = {}
        if not self._client.collection_exists(nazwa_kolekcji):
            self._client.create_collection(
                collection_name=nazwa_kolekcji,
                vectors_config=VectorParams(size=wymiar, distance=Distance.COSINE),
            )

    @staticmethod
    def _sha256(tekst: str) -> str:
        return hashlib.sha256(tekst.encode("utf-8")).hexdigest()

    @staticmethod
    def _punkt_uuid(doc_id: str) -> str:
        return str(uuid.uuid5(uuid.NAMESPACE_URL, f"doc:{doc_id}"))

    def zindeksuj_jesli_zmieniony(
        self,
        doc_id: str,
        tresc: str,
        wektor: list[float],
    ) -> bool:
        """Zapisuje dokument wyłącznie wtedy, gdy zmienił się jego skrót SHA-256.

        Zwraca True, jeśli wykonano zapis (upsert), lub False, jeśli dokument był aktualny.
        """
        nowy_hash = self._sha256(tresc)
        if self._hashe_dokumentow.get(doc_id) == nowy_hash:
            return False

        punkt = PointStruct(
            id=self._punkt_uuid(doc_id),
            vector=wektor,
            payload={"doc_id": doc_id, "tresc": tresc, "sha256": nowy_hash},
        )
        self._client.upsert(collection_name=self._kolekcja, points=[punkt])
        self._hashe_dokumentow[doc_id] = nowy_hash
        return True

    def usun_dokument(self, doc_id: str) -> None:
        """Usuwa dokument z indeksu wektorowego po metadanych `doc_id`."""
        self._client.delete(
            collection_name=self._kolekcja,
            points_selector=Filter(
                must=[FieldCondition(key="doc_id", match=MatchValue(value=doc_id))]
            ),
        )
        self._hashe_dokumentow.pop(doc_id, None)

    def szukaj(self, wektor_zapytania: list[float], limit: int = 10) -> list[KandydatRAG]:
        odp = self._client.query_points(
            collection_name=self._kolekcja,
            query=wektor_zapytania,
            limit=limit,
        )
        wyniki: list[KandydatRAG] = []
        for pkt in odp.points:
            payload = pkt.payload or {}
            wyniki.append(
                KandydatRAG(
                    doc_id=str(payload["doc_id"]),
                    tresc=str(payload["tresc"]),
                    score=float(pkt.score),
                )
            )
        return wyniki


class AdapterCohereRerank:
    """Produkcyjny adapter Cohere Rerank v2 API (`POST https://api.cohere.com/v2/rerank`)."""

    def __init__(
        self,
        api_key: str,
        model: str = "rerank-v3.5",
        *,
        http_client: httpx.AsyncClient,
    ) -> None:
        self._api_key = api_key
        self._model = model
        self._client = http_client

    async def rerankuj(
        self,
        zapytanie: str,
        kandydaci: list[KandydatRAG],
        top_n: int,
    ) -> list[KandydatRAG]:
        if not kandydaci:
            return []
        odp = await self._client.post(
            "https://api.cohere.com/v2/rerank",
            headers={"Authorization": f"Bearer {self._api_key}"},
            json={
                "model": self._model,
                "query": zapytanie,
                "documents": [k.tresc for k in kandydaci],
                "top_n": min(top_n, len(kandydaci)),
            },
        )
        odp.raise_for_status()
        dane = odp.json()
        wyniki: list[KandydatRAG] = []
        for pozycja in dane["results"]:
            idx = int(pozycja["index"])
            bazowy = kandydaci[idx]
            wyniki.append(
                KandydatRAG(
                    doc_id=bazowy.doc_id,
                    tresc=bazowy.tresc,
                    score=float(pozycja["relevance_score"]),
                )
            )
        return wyniki
