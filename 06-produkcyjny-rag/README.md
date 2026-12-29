# Moduł 6: Produkcyjny RAG — parsowanie dokumentów, hybryda `pgvector` + BM25, `Qdrant` i Rerankery

Naiwny prototyp RAG — wycięcie tekstu z PDF przez `pypdf`, pocięcie go co 500 znaków i wrzucenie do prostej bazy wektorowej — rozpada się w pierwszym tygodniu pracy z prawdziwymi dokumentami firmowymi: niszczy tabele, gubi kontekst nagłówków i myli dokładne kody błędów lub numery faktur. W tym module budujesz produkcyjny pipeline ingestii i dwustopniowego wyszukiwania: od hierarchicznego chunkingu (*parent-child*), przez **Contextual Retrieval**, ręczny **BM25** i **Reciprocal Rank Fusion (RRF)**, aż po indeksację przyrostową SHA-256 w **Qdrant**, schemat **PostgreSQL + `pgvector`** oraz **Reranking (Cohere API / Cross-Encoder)**.

## Spis lekcji

1. [Ingestia bez utraty tabel (`Docling`), chunking hierarchiczny, Contextual Retrieval i hybryda BM25 + RRF](01-ingestia-chunking-hierarchiczny-i-rrf.md)
2. [Bazy wektorowe w produkcji (`pgvector` vs `Qdrant`), indeksacja przyrostowa SHA-256 i dwustopniowy Reranking](02-qdrant-pgvector-rerank-i-przyrostowa-indeksacja.md)

## Tabela pokrycia planu

| Punkt planu (`PLAN_TUTORIALI_LLM_ENGINEER.md`) | Lekcja i sekcja |
| :--- | :--- |
| 6.1 Ingestia dokumentów bez straty struktury (`Docling` + fallback VLM), chunking semantyczny i hierarchiczny (*parent-child*) | [Lekcja 1 — sekcje 1 i 2](01-ingestia-chunking-hierarchiczny-i-rrf.md#1-dlaczego-pypdf-niszczy-dokumenty-i-jak-działa-docling--fallback-vlm) |
| 6.2 Contextual Retrieval i wyszukiwanie hybrydowe (Dense + BM25 / Postgres FTS przez Reciprocal Rank Fusion) | [Lekcja 1 — sekcje 2 i 3](01-ingestia-chunking-hierarchiczny-i-rrf.md#3-contextual-retrieval-bm25-i-fuzja-rrf-z-ręki) |
| 6.3 Porównanie i wdrożenie PostgreSQL + `pgvector` (HNSW, indeksy częściowe) oraz Qdrant | [Lekcja 2 — sekcje 1 i 2](02-qdrant-pgvector-rerank-i-przyrostowa-indeksacja.md#1-postgresql--pgvector-kontra-qdrant--porównanie-inżynierskie) |
| 6.3 Dwustopniowe wyszukiwanie z rerankerem (Cross-Encoder + Cohere Rerank) i indeksowanie przyrostowe SHA-256 | [Lekcja 2 — sekcje 2 i 3](02-qdrant-pgvector-rerank-i-przyrostowa-indeksacja.md#2-indeksacja-przyrostowa-sha-256-i-dwustopniowy-reranking) |

## Weryfikacja modułu (Faza 1 na żywo + Faza 2 `[TODO: LIVE-API]`)

```bash
cd llm-engineer-tutorial
nix-shell shell.nix --run '
  for d in 01-chunking-i-rrf 02-qdrant-i-rerank; do
    (cd 06-produkcyjny-rag/code/$d && uv sync && uv run ruff check . && uv run mypy . && uv run pytest -v) || exit 1
  done
'
```

Dzienniki weryfikacji:
- [weryfikacja/01-ingestia-chunking-hierarchiczny-i-rrf.md](weryfikacja/01-ingestia-chunking-hierarchiczny-i-rrf.md)
- [weryfikacja/02-qdrant-pgvector-rerank-i-przyrostowa-indeksacja.md](weryfikacja/02-qdrant-pgvector-rerank-i-przyrostowa-indeksacja.md)

---

[← Moduł 5: Context Engineering i Structured Outputs](../05-context-engineering-i-structured-outputs/README.md) | [Spis treści kursu](../README.md)
