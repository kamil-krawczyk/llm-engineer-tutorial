# Weryfikacja — Moduł 6, Lekcja 2 (`02-qdrant-pgvector-rerank-i-przyrostowa-indeksacja.md`)

- **Data weryfikacji:** 2026-12-29
- **Środowisko:** macOS (`darwin/arm64`, Apple M4 Pro), `nix-shell shell.nix`
- **Wersje:** `Python 3.12.16`, `qdrant-client 1.21.0`, `httpx 0.29.0`, `respx 0.23.1`, `pydantic 2.14.4`, `ruff 0.17.8`, `mypy 2.5.0`, `pytest 9.2.0`, `pytest-asyncio 1.5.0`

## Przebieg uruchomień (Faza 1 — na żywo na `QdrantClient(":memory:")` + `respx`)

1. **`uv sync`:** `Resolved 35 packages in 477ms`, `Installed 33 packages in 46ms`.
2. **`uv run ruff check .`:** `All checks passed!`.
3. **`uv run mypy .` (`strict = true`):** `Success: no issues found in 2 source files`.
4. **`uv run pytest -v`:** `2 passed in 2.02s`.
5. **Test mutacyjny:** wyłączenie deduplikacji SHA-256 (`if False:`) → `FAILED test_qdrant_i_rerank.py::test_indeks_qdrant_przyrostowy_pomija_niezmienione_i_obsluguje_usuwanie` → `MUTATION KILLED OK`. Mutacja cofnięta.

## Punkty odroczone do Fazy 2 (`[TODO: LIVE-API]`)

- `API-06-01` w `TODO_LIVE_API.md`: test live Recall@5 na embeddingach OpenAI/Gemini + Cohere Rerank oraz kontenerach Docker (`pgvector` + `qdrant`).
