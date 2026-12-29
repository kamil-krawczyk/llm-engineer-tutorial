# plik: 01-rbac-i-cytowania/rbac_i_cytowania.py
"""Enterprise RAG: twardy pre-filtering RBAC/ACL w Qdrant oraz weryfikacja cytowań [1], [2]."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass

from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    FieldCondition,
    Filter,
    MatchAny,
    MatchValue,
    PointStruct,
    VectorParams,
)

_CYTOWANIE_RE = re.compile(r"\[(\d+)\]")
FRAZA_BRAKU_DANYCH = "Brak wystarczających informacji w dostępnych źródłach."


@dataclass(frozen=True, slots=True)
class KontekstUzytkownika:
    """Tożsamość i uprawnienia zweryfikowane przez JWT/SSO (nigdy z treści promptu!)."""

    user_id: str
    tenant_id: str
    role: frozenset[str]


@dataclass(frozen=True, slots=True)
class DokumentACL:
    doc_id: str
    tenant_id: str
    dozwolone_role: list[str]
    tresc: str
    wektor: list[float]


@dataclass(frozen=True, slots=True)
class ZrodloCytowane:
    indeks: int
    doc_id: str
    tresc: str


class BezpiecznyIndeksRBAC:
    """Indeks Qdrant wymuszający pre-filtering po `tenant_id` i `dozwolone_role` PRZED Top-K."""

    def __init__(self, client: QdrantClient, kolekcja: str, wymiar: int) -> None:
        self._client = client
        self._kolekcja = kolekcja
        if not self._client.collection_exists(kolekcja):
            self._client.create_collection(
                collection_name=kolekcja,
                vectors_config=VectorParams(size=wymiar, distance=Distance.COSINE),
            )

    def dodaj_dokument(self, dok: DokumentACL) -> None:
        punkt = PointStruct(
            id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"{dok.tenant_id}:{dok.doc_id}")),
            vector=dok.wektor,
            payload={
                "doc_id": dok.doc_id,
                "tenant_id": dok.tenant_id,
                "dozwolone_role": dok.dozwolone_role,
                "tresc": dok.tresc,
            },
        )
        self._client.upsert(collection_name=self._kolekcja, points=[punkt])

    def szukaj_bezpiecznie(
        self,
        wektor_zapytania: list[float],
        uzytkownik: KontekstUzytkownika,
        limit: int = 3,
    ) -> list[ZrodloCytowane]:
        """Pre-filtering ACL: baza odrzuca nieuprawnione dokumenty PRZED wyborem Top-K."""
        if not uzytkownik.role:
            return []

        filtr_acl = Filter(
            must=[
                FieldCondition(key="tenant_id", match=MatchValue(value=uzytkownik.tenant_id)),
                FieldCondition(
                    key="dozwolone_role",
                    match=MatchAny(any=sorted(uzytkownik.role)),
                ),
            ]
        )
        odp = self._client.query_points(
            collection_name=self._kolekcja,
            query=wektor_zapytania,
            query_filter=filtr_acl,
            limit=limit,
        )
        return [
            ZrodloCytowane(
                indeks=idx,
                doc_id=str((pkt.payload or {})["doc_id"]),
                tresc=str((pkt.payload or {})["tresc"]),
            )
            for idx, pkt in enumerate(odp.points, start=1)
        ]

    def szukaj_naiwnie_postfiltering(
        self,
        wektor_zapytania: list[float],
        uzytkownik: KontekstUzytkownika,
        limit: int = 3,
    ) -> list[ZrodloCytowane]:
        """ANTYWZORZEC (tylko do demonstracji błędu): najpierw bierze Top-K, potem filtruje."""
        odp = self._client.query_points(
            collection_name=self._kolekcja,
            query=wektor_zapytania,
            limit=limit,
        )
        dopasowane: list[ZrodloCytowane] = []
        for pkt in odp.points:
            payload = pkt.payload or {}
            role_dok = set(payload.get("dozwolone_role", []))
            if payload.get("tenant_id") == uzytkownik.tenant_id and (role_dok & uzytkownik.role):
                dopasowane.append(
                    ZrodloCytowane(
                        indeks=len(dopasowane) + 1,
                        doc_id=str(payload["doc_id"]),
                        tresc=str(payload["tresc"]),
                    )
                )
        return dopasowane


@dataclass(frozen=True, slots=True)
class RaportCytowan:
    poprawna: bool
    uzyte_indeksy: list[int]
    nieistniejace_indeksy: list[int]
    powod_bledu: str | None = None


def zweryfikuj_cytowania(
    odpowiedz_modelu: str,
    dostepne_zrodla: list[ZrodloCytowane],
) -> RaportCytowan:
    """Weryfikuje po stronie kodu, czy odpowiedź opiera się wyłącznie na istniejących źródłach."""
    if not dostepne_zrodla:
        if FRAZA_BRAKU_DANYCH in odpowiedz_modelu:
            return RaportCytowan(True, [], [])
        return RaportCytowan(
            False,
            [],
            [],
            "Brak źródeł, a model wygenerował odpowiedź zamiast odmowy.",
        )

    if FRAZA_BRAKU_DANYCH in odpowiedz_modelu:
        return RaportCytowan(True, [], [])

    znalezione = [int(m) for m in _CYTOWANIE_RE.findall(odpowiedz_modelu)]
    if not znalezione:
        return RaportCytowan(
            False,
            [],
            [],
            "Odpowiedź nie zawiera ani jednego cytowania [n] mimo obecności źródeł.",
        )

    dozwolone = {z.indeks for z in dostepne_zrodla}
    zmyslone = sorted({idx for idx in znalezione if idx not in dozwolone})
    if zmyslone:
        return RaportCytowan(
            False,
            sorted(set(znalezione)),
            zmyslone,
            f"Wykryto zmyślone indeksy cytowań spoza dostępnych źródeł: {zmyslone}.",
        )
    return RaportCytowan(True, sorted(set(znalezione)), [])
