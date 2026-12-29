---
id: llm-eng-06-02
title: Bazy wektorowe (pgvector vs Qdrant), indeksacja przyrostowa SHA-256 i Reranking
difficulty: Średni
section: Część III — Produkcyjny RAG
prerequisites:
  - 01-ingestia-chunking-hierarchiczny-i-rrf.md
---

# 2. Bazy wektorowe w produkcji (`pgvector` vs `Qdrant`), indeksacja przyrostowa SHA-256 i dwustopniowy Reranking

## Informacje o module

- **Poziom trudności:** Średni.
- **Wymagania wstępne:** [Lekcja 1: Ingestia, chunking hierarchiczny i RRF](01-ingestia-chunking-hierarchiczny-i-rrf.md). W Fazie 1 uruchamiamy prawdziwy `qdrant-client 1.21.0` w trybie `:memory:` oraz testujemy adapter **Cohere Rerank v2** pod `respx` — bez potrzeby płacenia za API ani uruchamiania Dockera.
- **Cele nauki:** Po tej lekcji potrafisz:
  1. Porównać architektonicznie **PostgreSQL + `pgvector`** (HNSW, `tsvector` GIN, indeksy częściowe, ACID) i **Qdrant** (Rust HNSW, filtry payloadowe, skalowanie) oraz wybrać właściwą bazę dla danej skali i wymagań zespołu.
  2. Zaprojektować **idempotentną indeksację przyrostową** opartą na skrótach **SHA-256** i deterministycznym `UUIDv5`, oszczędzając ponad 95% kosztów ponownego liczenia embeddingów przy nocnych synchronizacjach.
  3. Wyjaśnić różnicę pod spodem między **Bi-Encoderem** (szybki etap 1: 1 000 000 → 30 kandydatów) a **Cross-Encoderem / Rerankerem** (precyzyjny etap 2: 30 → 5 najlepszych) i zaimplementować adapter **Cohere Rerank v2 API**.

---

W pierwszej lekcji zbudowaliśmy wyszukiwanie w pamięci w `numpy` i czystym Pythonie. Na produkcji dokumenty jednak żyją: codziennie powstają nowe wersje regulaminów, stare aneksy są usuwane, baza rośnie ze stu stron do miliona fragmentów, a po restarcie serwera `FastAPI` indeks nie może zniknąć z pamięci RAM. Potrzebujesz trwałej bazy wektorowej z szybkim indeksem przybliżonym **HNSW** (*Hierarchical Navigable Small World*), mechanizmu przyrostowego odświeżania zmienionych plików oraz drugiego etapu precyzyjnego sortowania (**Rerankingu**).

## 1. PostgreSQL + `pgvector` kontra `Qdrant` — porównanie inżynierskie

Na rozmowach rekrutacyjnych pytanie *„Czy postawiłbyś osobną bazę wektorową, czy `pgvector` w Postgresie?”* jest jednym z najlepszych testów dojrzałości inżynierskiej. Junior bez wahania wylicza modne bazy wektorowe; doświadczony inżynier pyta o skalę, transakcyjność i uprawnienia.

**PostgreSQL + `pgvector`** jest domyślnym wyborem dla większości systemów enterprise poniżej **5–10 milionów wektorów**:
- Masz już Postgresa w firmie (backupy, replikacja, monitoring, kontrola dostępu). Zero nowej bazy do utrzymania o 3 w nocy.
- **Spójność ACID z metadanymi i uprawnieniami RBAC:** usunięcie dokumentu albo zmiana roli użytkownika odbywa się w **jednej transakcji SQL** razem z wektorami i indeksem pełnotekstowym `tsvector` — nie ma problemu „sierocych wektorów” z dokumentów usuniętych przed godziną.
- Wspiera indeksy **HNSW** (`USING hnsw (embedding vector_cosine_ops)`) oraz **indeksy częściowe** (*partial indexes*, np. `WHERE tenant_id = 'acme' AND deleted_at IS NULL`), które drastycznie przyspieszają zapytania w architekturze wielodostępowej (*multi-tenant*).

Oto produkcyjny schemat SQL `pgvector` łączący wyszukiwanie gęste, pełnotekstowe FTS i indeksację przyrostową po SHA-256 (gotowy do uruchomienia na naszym kontenerze `postgres` z `docker-compose.yml` w Fazie 2):

```sql
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS rag_chunks (
    chunk_id      TEXT PRIMARY KEY,
    doc_id        TEXT NOT NULL,
    tenant_id     TEXT NOT NULL,
    content       TEXT NOT NULL,
    content_sha256 CHAR(64) NOT NULL,
    embedding     vector(1536) NOT NULL,
    tsv           tsvector GENERATED ALWAYS AS (to_tsvector('simple', content)) STORED,
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Indeks HNSW dla wyszukiwania gęstego (cosine distance <=>)
CREATE INDEX IF NOT EXISTS idx_rag_chunks_hnsw
    ON rag_chunks USING hnsw (embedding vector_cosine_ops)
    WITH (m = 16, ef_construction = 64);

-- Indeks GIN dla wyszukiwania leksykalnego FTS
CREATE INDEX IF NOT EXISTS idx_rag_chunks_tsv
    ON rag_chunks USING gin (tsv);

-- Indeks pod szybkie pre-filtrowanie po najemcy i usuwanie po doc_id
CREATE INDEX IF NOT EXISTS idx_rag_chunks_tenant_doc
    ON rag_chunks (tenant_id, doc_id);
```

Kiedy więc warto postawić **Qdrant** (napisany w Rust, również obecny w naszym `docker-compose.yml`)?
1. Gdy skala rośnie powyżej **10–50 milionów wektorów** i potrzebujesz natywnego shardingu poziomego, kwantyzacji wektorów w locie (np. *scalar quantization* `int8` tnąca zużycie RAM 4× przy zachowaniu ~99% recall) oraz pamięci mapowanej na dysku (`mmap`).
2. Gdy potrzebujesz zaawansowanego **filtrowanego HNSW (*filterable HNSW*)**: w starszych wersjach `pgvector` ostre filtry `WHERE` połączone z HNSW potrafiły zwracać mniej niż `k` wyników (problem *post-filtering exhaustion*, dopiero nowsze `iterative_scan` go łagodzi), natomiast Qdrant wplata indeksy metadanych (*payload indexes*) bezpośrednio w krawędzie grafu HNSW!
3. Gdy w jednym zapytaniu chcesz natywnie łączyć wektory gęste, wektory rzadkie (*sparse vectors*) i wielowektorowe (ColBERT) z wbudowanym RRF po stronie serwera.

Ogromną zaletą biblioteki `qdrant-client` w Pythonie jest też tryb lokalny **`QdrantClient(":memory:")`**, który implementuje dokładnie to samo API (`create_collection`, `upsert`, `query_points`, `delete` z `Filter`) w pamięci — dzięki czemu testy integracyjne w CI działają w ~0,3 s bez uruchamiania Dockera!

## 2. Indeksacja przyrostowa SHA-256 i dwustopniowy Reranking

Załóżmy, że Twoja firma trzyma w bazie wiedzy 50 000 dokumentów (średnio po 2 000 tokenów = 100 milionów tokenów), a codziennie zmienia się tylko 1% z nich (500 dokumentów). Jeśli Twój nocny skrypt ingestii robi codziennie `DROP` i indeksuje wszystko od zera, to co noc niepotrzebnie przelicza 99 milionów niezmienionych tokenów (dla `text-embedding-3-large` po \$0,13 / 1M to \$13/noc = **\$390/miesiąc**, a przy Contextual Retrieval z LLM nawet kilkaset dolarów tygodniowo) i powoduje chwilowe puste wyniki wyszukiwania!

Rozwiązaniem jest **idempotentna indeksacja przyrostowa**:
1. Dla każdego dokumentu wyliczasz deterministyczny identyfikator punktu w bazie wektorowej **`uuid.uuid5(uuid.NAMESPACE_URL, f"doc:{doc_id}")`** (ponowne zapisanie tego samego dokumentu nadpisuje dokładnie ten sam punkt przez `upsert` — zero duplikatów!).
2. Wyliczasz skrót kryptograficzny **`SHA-256`** treści dokumentu i porównujesz go z ostatnio zindeksowanym skrótem. Jeśli skrót się zgadza — **pomijasz** generowanie embeddingu i zapis do bazy (koszt \$0,00, czas < 1 ms).
3. Jeśli dokument zniknął ze źródła (np. usunięto plik z Google Drive / Confluence), wywołujesz `usun_dokument(doc_id)`, które usuwa punkty filtrem po `doc_id` i natychmiast czyści indeks.

```mermaid
flowchart LR
    Q["Zapytanie"] --> E1["Etap 1: Bi-Encoder (Qdrant / pgvector + BM25)"]
    E1 -->|"Top-30 kandydatów (~15 ms)"| E2["Etap 2: Cross-Encoder / Cohere Rerank"]
    E2 -->|"Top-5 precyzyjnych fragmentów (~120 ms)"| LLM["Kontekst dla modelu Frontier"]
```

Po co jednak po tak dobrym wyszukiwaniu hybrydowym dokładamy jeszcze **Etap 2: Reranker**? Kluczem jest różnica architektury sieci neuronowej:
- **Bi-Encoder (model embeddingowy)** koduje zapytanie $q$ oraz każdy dokument $d$ **całkowicie osobno**, ściskając cały akapit w jeden 1536-wymiarowy wektor. Dzięki temu można zindeksować miliony dokumentów z góry i wyszukać Top-30 w 15 ms — ale wektor dokumentu nigdy nie „widział” konkretnego pytania podczas kodowania.
- **Cross-Encoder (Reranker, np. `Cohere rerank-v3.5` albo lokalny `bge-reranker-v2-m3`)** skleja parę `[zapytanie, dokument]` razem i przepuszcza ją wspólnie przez wszystkie warstwy pełnej uwagi (*cross-attention*). Każdy token pytania bezpośrednio wchodzi w interakcję z każdym tokenem dokumentu, dając drastycznie dokładniejszą ocenę trafności `relevance_score`!

Policzmy koszt i latencję: uruchomienie Cross-Encodera na 1 000 000 dokumentów trwałoby godziny — dlatego **nigdy** nie używasz go jako Etapu 1. Uruchomienie go wyłącznie na **30 kandydatach** zwróconych przez Qdrant/pgvector trwa ok. **80–150 ms** i w Cohere Rerank kosztuje ok. **\$0,002 za wyszukiwanie** (\$2 za 1 000 zapytań, często zwracając się z nawiązką, bo zamiast wysyłać do drogiego LLM 15 niepewnych dokumentów wysyłasz tylko 4 idealne!).

## 3. Kompletny kod, weryfikacja na `qdrant-client` i test mutacyjny

Poniżej znajdują się kompletne pliki z katalogu `code/02-qdrant-i-rerank/`.

```toml
# plik: 02-qdrant-i-rerank/pyproject.toml
[project]
name = "m06-qdrant-i-rerank"
version = "0.1.0"
description = "Moduł 6, Lekcja 2: Qdrant, indeksacja przyrostowa SHA-256 i dwustopniowy Reranking."
requires-python = ">=3.12"
dependencies = [
    "httpx>=0.28.0",
    "pydantic>=2.10.0",
    "qdrant-client>=1.13.0",
]

[dependency-groups]
dev = [
    "mypy>=1.14.0",
    "pytest>=8.3.0",
    "pytest-asyncio>=0.25.0",
    "respx>=0.22.0",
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
asyncio_mode = "auto"
asyncio_default_fixture_loop_scope = "function"
```

```python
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
```

```python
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
```

Wszystkie testy przeszły na żywo na `qdrant-client==1.21.0` w `2.02s`, z zerem błędów `ruff` i `mypy --strict`. W **teście mutacyjnym** wyłączyliśmy sprawdzanie skrótu SHA-256 (`if False:`) — test natychmiast to wykrył (`AssertionError: assert not True`), potwierdzając ochronę przed kosztownym przeindeksowywaniem niezmienionych dokumentów (szczegóły w [dzienniku weryfikacji](weryfikacja/02-qdrant-pgvector-rerank-i-przyrostowa-indeksacja.md)).

> [!NOTE] [TODO: LIVE-API]
> Porównanie na żywo metryki Recall@5 na embeddingach OpenAI/Gemini + live **Cohere Rerank** (`COHERE_API_KEY`) oraz test na kontenerach `postgres` (`pgvector`) i `qdrant` z `docker-compose.yml` zostały wpisane do Fazy 2 jako pozycja **`API-06-01`** w [TODO_LIVE_API.md](../TODO_LIVE_API.md) (szacowany koszt: ok. \$0,05).

## Ćwiczenia

1. **Trwały stan hashy SHA-256 po restarcie procesu:** W naszej klasie `IndeksPrzyrostowyQdrant` słownik `self._hashe_dokumentow` żyje w pamięci RAM — po restarcie serwera `FastAPI` wszystkie dokumenty zostałyby przy pierwszym starcie przeindeksowane ponownie. Zaproponuj, jak odczytać dotychczasowy `sha256` bezpośrednio z payloadu istniejącego punktu w Qdrant (`self._client.retrieve(ids=[uuid])`) zamiast trzymać go w słowniku RAM.
2. **Próg odcięcia po rerankingu (*score threshold*):** W `AdapterCohereRerank.rerankuj` zwracamy zawsze `top_n` dokumentów, nawet jeśli wszystkie mają bardzo niski `relevance_score` (np. `0.08`), bo w bazie w ogóle nie ma odpowiedzi na pytanie. Dodaj parametr `min_score: float = 0.25`, odfiltruj wyniki poniżej progu i wyjaśnij, jak to ogranicza halucynacje modelu LLM.
3. **Decyzja architektoniczna (`pgvector` vs `Qdrant`):** Startup B2B ma 300 000 dokumentów (ok. 1,5 mln chunków), 200 firm-klientów ze ścisłą izolacją uprawnień i 3-osobowy zespół backendowy znający świetnie PostgreSQL. Wybierz między `pgvector` a `Qdrant` i podaj 3 konkretne argumenty liczbowe/operacyjne.

<details>
<summary>Rozwiązania referencyjne</summary>

1. **Odczyt SHA-256 prosto z Qdranta:**
   - Zamiast `self._hashe_dokumentow.get(doc_id)` wywołujesz `istniejace = self._client.retrieve(collection_name=self._kolekcja, ids=[punkt_id], with_payload=True, with_vectors=False)`.
   - Jeśli `istniejace` nie jest puste i `(istniejace[0].payload or {}).get("sha256") == nowy_hash`, zwracasz `False`. Indeksator staje się całkowicie bezstanowy i odporny na restarty kontenerów.

2. **Próg odcięcia `min_score`:**
   - Filtrujesz `[w for w in wyniki if w.score >= min_score]`. Gdy lista po reranku jest pusta, w ogóle **nie wywołujesz drogiego modelu Frontier** (lub przekazujesz pusty kontekst z instrukcją odpowiedzi „brak informacji w źródłach”) — tniesz jednocześnie halucynacje i rachunek API.

3. **Wybór dla 1,5 mln chunków i 3-osobowego zespołu:**
   - **PostgreSQL + `pgvector`** jest tu wyraźnie lepszym wyborem: 1,5 mln wektorów `float32` 1536-D to ok. 9 GB surowych wektorów (~15 GB z HNSW), co bez trudu mieści się w jednej instancji Postgresa z 32–64 GB RAM.
   - Zespół dostaje transakcyjny RBAC w SQL (Zero desynchronizacji uprawnień), wbudowany FTS + HNSW w jednym zapytaniu i zero dodatkowego klastra do backupu i dyżurów on-call.

</details>

## Ściągawka

| Element architektury | `PostgreSQL + pgvector` | `Qdrant` |
| :--- | :--- | :--- |
| Optymalna skala | Do ~5–10 mln wektorów | Od ~5 mln do 100+ mln wektorów |
| Spójność z uprawnieniami (RBAC) | Natywne transakcje ACID w jednej bazie | Wymaga synchronizacji payloadów (CDC/outbox) |
| Filtrowanie metadanych | Indeksy częściowe + `iterative_scan` | Natywne filtrowane HNSW (bardzo szybkie) |
| Wyszukiwanie hybrydowe | `pgvector` + `tsvector` GIN + RRF w SQL | Dense + Sparse vectors + RRF na serwerze |
| Testy jednostkowe CI | SQLite / kontener Postgres | Natywne `QdrantClient(":memory:")` (0,3 s) |

## Podsumowanie

1. Wybór między `pgvector` a `Qdrant` jest decyzją inżynierską opartą na skali i spójności transakcyjnej: do kilku milionów wektorów w systemach z twardymi uprawnieniami `pgvector` eliminuje cały osobny klaster, natomiast Qdrant wygrywa przy dziesiątkach milionów wektorów, kwantyzacji `int8` i filtrowanym HNSW.
2. Idempotentna indeksacja przyrostowa (deterministyczny `UUIDv5` + kontrola `SHA-256`) zapobiega duplikatom i zbędnym kosztom ponownego liczenia embeddingów niezmienionych plików.
3. Dwustopniowy pipeline (szybki Bi-Encoder Top-30 → precyzyjny Cross-Encoder / Cohere Rerank Top-5) daje ogromny skok jakości kontekstu przy pomijalnym koszcie ok. \$0,002 na zapytanie.

---

**Poprzednia lekcja:** [1. Ingestia bez utraty tabel (`Docling`), chunking hierarchiczny, Contextual Retrieval i hybryda BM25 + RRF](01-ingestia-chunking-hierarchiczny-i-rrf.md) · **Następny moduł:** [Moduł 7: Enterprise RAG — uprawnienia dokumentowe (RBAC/ACL), twarde cytowanie i Text-to-SQL](../07-enterprise-rag-rbac-sql/README.md) · [Spis treści modułu](README.md) · [Spis treści serii](../README.md)
