# Moduł 17: Projekt Flagowy — „Enterprise AI Copilots Platform” (Production-Grade)

Projekt portfolio łączący w jedną uruchamialną, wielowarstwową platformę `FastAPI` wszystkie kluczowe wzorce z Modułów 0–16: **wstrzykiwanie zależności (`Protocol`) dla trybu `test` ($0) i `live` (AI Gateway / Qdrant / Redis / Langfuse)**, **multi-tenant rate limiting**, **Guardrails & PII Vault**, **hybrydowy Enterprise RAG (RRF + pre-filtering RBAC/ACL)**, **wektorowy Semantic Cache izolowany per `(tenant, role)`**, **trwały Human-in-the-Loop w SQLite**, **asynchroniczny streaming typowanych zdarzeń SSE/AG-UI**, **sondy Kubernetes (`/healthz`, `/readyz`) + graceful shutdown**, **multi-stage `Dockerfile` z `uv`**, **GitHub Actions CI** oraz **pakiet 64 testów Evals i bezpieczeństwa**.

## Spis lekcji

1. [01. Architektura v2, ADR-y i produkcyjne wdrożenie Enterprise AI Copilots Platform](01-architektura-adr-i-wdrozenie-enterprise-copilot.md)

## Tabela pokrycia planu

| Punkt planu (Moduł 17) | Lekcja i sekcja |
| :--- | :--- |
| Architektura DI (`Protocol`: `RetrieverRBAC`, `SemanticCacheStore`, `RouterLLMProtocol`, `MagazynHITL`) + tryb `live` (`AdapterLiveAIGateway`) | [Lekcja 1, sekcje 1–2](01-architektura-adr-i-wdrozenie-enterprise-copilot.md#1-architektura-end-to-end-i-kluczowe-decyzje-adr) |
| Backend `FastAPI` (async + typowany streaming zdarzeń SSE/AG-UI + `/healthz`/`/readyz` + draining + multi-tenant 429) | [Lekcja 1, sekcje 2–3](01-architektura-adr-i-wdrozenie-enterprise-copilot.md#2-adaptery-di-rdzeń-platformy-i-warstwa-fastapi) |
| Enterprise RAG (hybryda RRF + RBAC/ACL) + wektorowy Semantic Cache + trwały HITL SQLite + Guardrails & PII Vault | [Lekcja 1, sekcja 2](01-architektura-adr-i-wdrozenie-enterprise-copilot.md#2-adaptery-di-rdzeń-platformy-i-warstwa-fastapi) |
| Multi-stage `Dockerfile` + GitHub Actions CI + pakiet 64 testów Evals i raport FinOps | [Lekcja 1, sekcja 3](01-architektura-adr-i-wdrozenie-enterprise-copilot.md#3-dockerfile-pakiet-64-testów-evals-i-raport-finops) |

## Kod i weryfikacja

- [code/enterprise-copilot-platform/](code/enterprise-copilot-platform/) — pełna aplikacja (`adapters.py`, `platform_core.py`, `app.py`, `Dockerfile`, `test_platform_evals.py`: **64 passed**, `ruff`, `mypy --strict`).
- Potok CI: [.github/workflows/ci.yml](../.github/workflows/ci.yml).
- Dziennik weryfikacji: [weryfikacja/01-architektura-adr-i-wdrozenie-enterprise-copilot.md](weryfikacja/01-architektura-adr-i-wdrozenie-enterprise-copilot.md).

---

Poprzedni moduł: [Moduł 16: Multimodal i Voice Agents](../16-multimodal-i-voice-agents/README.md) | Następny moduł: [Moduł 18: LLM System Design i Rekrutacja](../18-system-design-i-rekrutacja/README.md) | [Spis treści](../README.md)
