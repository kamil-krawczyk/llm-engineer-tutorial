# LLM Engineer / Applied AI Engineer (0 → Hero): od Pythona do produkcyjnych systemów AI

Kompleksowy, w 100% samowystarczalny kurs **Applied AI / LLM Engineeringu (Moduły 0–18)** dla programistów znających już inny język statycznie typowany (np. Go lub Dart/Flutter), którzy zaczynają zarówno z Pythonem, jak i z fundamentami modeli językowych od zera i chcą dojść do poziomu **Mid → Senior Applied AI Engineer / AI Engineer** gotowego na realia rynku 2026–2027.

> **Informacja o sposobie powstania materiału:** Ten tutorial został przygotowany z asystą AI pod nadzorem merytorycznym autora. Wszystkie przykłady kodu i testy zostały uruchomione oraz zweryfikowane lokalnie, a spójność lekcji z plikami źródłowymi kontroluje automatyczny walidator `narzedzia/sprawdz_lekcje.py` oraz potok CI [.github/workflows/ci.yml](.github/workflows/ci.yml) (kroki wymagające zewnętrznych kluczy API lub Dockera są jawnie oznaczone w `TODO_LIVE_API.md`).

## Strategia dwuetapowa (Faza 1 → Faza 2)

1. **Faza 1 (lokalna, bez kont i płatnych kluczy API):** pełny, uruchamialny kod w Pythonie z oficjalnymi SDK (`openai`, `anthropic`, `google-genai`, `pydantic-ai`, `langgraph`, `langgraph-checkpoint-sqlite`, `mcp`, `fastapi`, `qdrant-client`, `redis`, `sqlglot`, `opentelemetry-sdk`), w 100% zweryfikowany lokalnie przez `uv`, `ruff`, `mypy --strict`, `pytest`, testy sieciowe `respx`/`httpx2`, `TestModel`, testy mutacyjne oraz walidator `narzedzia/sprawdz_lekcje.py`.
2. **Faza 2 (weryfikacja LIVE API / Docker / GPU):** uruchomienie wszystkich miejsc oznaczonych tagiem `[TODO: LIVE-API]` oraz `[TODO: DOCKER]` zebranych w centralnym rejestrze [TODO_LIVE_API.md](TODO_LIVE_API.md).

## Słownik pojęć

Wszystkie kluczowe skróty i terminy inżynierskie używane w kursie są zebrane w [Słowniku pojęć inżynierskich](SLOWNIK_LLM_ENG.md).

## Spis modułów

| Moduł | Katalog | Zakres | Status Fazy 1 |
| :--- | :--- | :--- | :--- |
| 0 | [00-srodowisko-i-narzedzia/](00-srodowisko-i-narzedzia/README.md) | Środowisko: `uv`, `ruff`, `mypy --strict`, `pydantic-settings`, Docker | Zweryfikowany (`[TODO: DOCKER]`) |
| 1 | [01-python-podstawy-i-pydantic/](01-python-podstawy-i-pydantic/README.md) | Python od zera: model pamięci, `typing`, `Pydantic v2`, `pytest` | 100% na żywo |
| 2 | [02-python-async-fastapi-dane/](02-python-async-fastapi-dane/README.md) | GIL, `asyncio`, `httpx`, `FastAPI` (SSE), `numpy`/`pandas` | 100% na żywo |
| 3 | [03-fundamenty-llm-dla-ai-engineera/](03-fundamenty-llm-dla-ai-engineera/README.md) | Fundamenty LLM: cykl życia, bezstanowość, BPE (EN vs PL), Attention/GQA, KV Cache, Prefill/Decode, sampling, Constrained Decoding, kwantyzacja | 100% na żywo |
| 4 | [04-frontier-api-multi-provider/](04-frontier-api-multi-provider/README.md) | OpenAI (**Responses API** + Chat), Anthropic, Gemini, Multi-Provider Routing, Prompt Caching, Batch API | Faza 1 OK (`[TODO: LIVE-API]`) |
| 5 | [05-context-engineering-i-structured-outputs/](05-context-engineering-i-structured-outputs/README.md) | Context Engineering, Reasoning Models, Structured Outputs | Faza 1 OK (`[TODO: LIVE-API]`) |
| 6 | [06-produkcyjny-rag/](06-produkcyjny-rag/README.md) | Docling, chunking hierarchiczny, Contextual Retrieval, RRF, `pgvector`, Qdrant, Rerank | Faza 1 OK (`[TODO: LIVE-API]`) |
| 7 | [07-enterprise-rag-rbac-sql/](07-enterprise-rag-rbac-sql/README.md) | Document-level RBAC/ACL, cytowania, bezpieczny Text-to-SQL (`sqlglot`), **Agentic RAG i kryteria GraphRAG** | Faza 1 OK (`[TODO: LIVE-API]`) |
| 8 | [08-wzorce-agentowe-i-tool-use/](08-wzorce-agentowe-i-tool-use/README.md) | 5 wzorców workflow vs agenty, pętla Tool Use od zera, limity budżetu, Human-in-the-Loop | Faza 1 OK (`[TODO: LIVE-API]`) |
| 9 | [09-mcp-pydanticai-langgraph/](09-mcp-pydanticai-langgraph/README.md) | **Bezpieczny MCP v2** (`stdio` + `Streamable HTTP` + OOB/OAuth 2.1 + Tool Pinning), `PydanticAI`, `LangGraph` + trwały `SqliteSaver`/`PostgresSaver` | Faza 1 OK (`[TODO: LIVE-API]`) |
| 10 | [10-harness-multi-agent-pamiec-i-durable-execution/](10-harness-multi-agent-pamiec-i-durable-execution/README.md) | **Harness Engineering** (Offloading, Compaction, Progressive Disclosure), **Multi-Agent & A2A**, **Pamięć Warstwowa**, **Durable Execution (Temporal)** i **Docker/E2B Sandboxing** | 100% na żywo (`[TODO: DOCKER]`) |
| 11 | [11-evals-i-obserwowalnosc/](11-evals-i-obserwowalnosc/README.md) | Langfuse + OpenTelemetry, Error Analysis, RAG Evals, *Cohen's kappa*, CI Eval Gate, **Agent Evals (Trajectory, `pass@k` vs `pass^k`, Multi-Turn Simulator)** | Faza 1 OK (`[TODO: LIVE-API]`) |
| 12 | [12-bezpieczenstwo-i-guardrails/](12-bezpieczenstwo-i-guardrails/README.md) | OWASP LLM Top 10, Prompt Injection, **bezpieczeństwo MCP i agentów**, PII Vault, Guardrails, ZDR / RODO / EU AI Act | Faza 1 OK (`[TODO: LIVE-API]`) |
| 13 | [13-finetuning-destylacja-chmura/](13-finetuning-destylacja-chmura/README.md) | Fine-tuning SFT/LoRA, destylacja, DPO/GRPO/RFT, wykrywanie data leakage | Faza 1 OK (`[TODO: LIVE-API]`) |
| 14 | [14-serving-vllm-i-finops/](14-serving-vllm-i-finops/README.md) | `vLLM`/SGLang, PagedAttention, Continuous Batching, Semantic Cache (Redis), FinOps TCO | Faza 1 OK (`[TODO: LIVE-API]`) |
| 15 | [15-cloud-ai-gateway-i-deployment/](15-cloud-ai-gateway-i-deployment/README.md) | **Chmura Enterprise (AWS Bedrock, GCP Vertex AI, Azure Foundry UE)**, **AI Gateway (`LiteLLM Proxy`)**, multi-stage `Dockerfile` z `uv`, `/healthz`/`/readyz`, Graceful Shutdown SSE | 100% na żywo (`[TODO: DOCKER]`) |
| 16 | [16-multimodal-i-voice-agents/](16-multimodal-i-voice-agents/README.md) | Vision/Faktury, Realtime Voice (WebSocket + **WebRTC / LiveKit / Pipecat**), **Browser Use / Computer Use i Streaming UI Events (SSE/AG-UI)** | Faza 1 OK (`[TODO: LIVE-API]`) |
| 17 | [17-projekt-flagowy-enterprise-copilot/](17-projekt-flagowy-enterprise-copilot/README.md) | **Projekt flagowy: Enterprise AI Copilots Platform** (DI `Protocol`, hybrydowy RBAC RAG, wektorowy Semantic Cache, trwały HITL SQLite, AG-UI SSE, K8s probes, `Dockerfile`, CI, 64 testy Evals) | Faza 1 OK (`[TODO: LIVE-API]`) |
| 18 | [18-system-design-i-rekrutacja/](18-system-design-i-rekrutacja/README.md) | 4 pełne case studies LLM System Design (ADR + kalkulatory), rekrutacja Mid/Senior, **Applied AI Discovery & Feasibility** i obrona portfolio | 100% na żywo |
