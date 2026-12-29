# Moduł 7: Enterprise RAG — uprawnienia dokumentowe (RBAC/ACL), twarde cytowanie i Text-to-SQL

To jest moduł, który odróżnia demo z hackathonu od systemu gotowego na audyt bezpieczeństwa w firmie B2B. W środowisku korporacyjnym jeden wyciek listy płac zarządu przez źle przefiltrowany RAG albo jedno złośliwe `DELETE` wygenerowane w Text-to-SQL kończy projekt pierwszego dnia. Budujesz tu trzy filary **Enterprise RAG**: **pre-filtering uprawnień RBAC/ACL** na poziomie bazy, deterministyczny **weryfikator twardych cytowań `[1]`, `[2]`** z wykrywaniem halucynacji oraz **bezpieczny silnik Text-to-SQL** chroniony walidacją drzewa AST (`sqlglot`) i połączeniem `READ ONLY`.

## Spis lekcji

1. [Document-level Security (RBAC/ACL pre-filtering) i weryfikacja cytowań przeciw halucynacjom](01-rbac-acl-prefiltering-i-weryfikacja-cytowan.md)
2. [Hybryda RAG + bezpieczny Text-to-SQL (walidacja AST w `sqlglot` i obrona w głąb)](02-bezpieczny-text-to-sql-i-ast-sqlglot.md)
3. [Agentic RAG (iteracyjne wyszukiwanie, RAG/Grep/SQL) i kiedy wdrażać GraphRAG](03-agentic-rag-i-kiedy-graphrag.md)

## Tabela pokrycia planu

| Punkt planu (`PLAN_TUTORIALI_LLM_ENGINEER.md`) | Lekcja i sekcja |
| :--- | :--- |
| 7.1 Document-level Security (RBAC/ACL): dlaczego post-filtering psuje RAG, pre-filtering w Qdrant i `pgvector` | [Lekcja 1 — sekcje 1 i 2](01-rbac-acl-prefiltering-i-weryfikacja-cytowan.md#1-dlaczego-post-filtering-uprawnień-w-rag-kończy-się-awarią-lub-wyciekiem) |
| 7.2 Uziemienie (*Groundedness*), weryfikacja cytowań `[1]`, `[2]` po stronie kodu i odmowa „brak informacji” | [Lekcja 1 — sekcje 3 i 4](01-rbac-acl-prefiltering-i-weryfikacja-cytowan.md#3-twarde-cytowania-i-weryfikacja-uziemienia-po-stronie-kodu) |
| 7.3 Hybryda RAG + Text-to-SQL: kiedy dokumenty nie wystarczą, walidacja AST przez `sqlglot`, rola `READ ONLY`, `LIMIT` i timeout | [Lekcja 2 — sekcje 1, 2 i 3](02-bezpieczny-text-to-sql-i-ast-sqlglot.md#1-kiedy-rag-przegrywa-z-sql-i-dlaczego-regex-nie-zabezpiecza-bazy) |
| 7.4 Agentic RAG (iteracyjne wyszukiwanie wieloźródłowe, limit kroków, odmowa bez dowodów) i kryteria wdrożenia GraphRAG | [Lekcja 3 — sekcje 1, 2 i 3](03-agentic-rag-i-kiedy-graphrag.md#1-statyczny-rag-kontra-agentic-rag) |

## Weryfikacja modułu (Faza 1 na żywo + Faza 2 `[TODO: LIVE-API]`)

```bash
cd llm-engineer-tutorial
nix-shell shell.nix --run '
  for d in 01-rbac-i-cytowania 02-bezpieczny-text-to-sql 03-agentic-rag; do
    (cd 07-enterprise-rag-rbac-sql/code/$d && uv sync && uv run ruff check . && uv run mypy . && uv run pytest -v) || exit 1
  done
'
```

Dzienniki weryfikacji:
- [weryfikacja/01-rbac-acl-prefiltering-i-weryfikacja-cytowan.md](weryfikacja/01-rbac-acl-prefiltering-i-weryfikacja-cytowan.md)
- [weryfikacja/02-bezpieczny-text-to-sql-i-ast-sqlglot.md](weryfikacja/02-bezpieczny-text-to-sql-i-ast-sqlglot.md)
- [weryfikacja/03-agentic-rag-i-kiedy-graphrag.md](weryfikacja/03-agentic-rag-i-kiedy-graphrag.md)

---

[← Moduł 6: Produkcyjny RAG](../06-produkcyjny-rag/README.md) | [Spis treści kursu](../README.md)
