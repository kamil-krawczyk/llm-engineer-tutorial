# Rejestr weryfikacji odroczonej do Fazy 2 (`[TODO: LIVE-API]` i `[TODO: DOCKER]`)

Ten plik jest centralnym rejestrem wszystkich kroków w `llm-engineer-tutorial` (v2: Moduły 0–18), których nie uruchamialiśmy w Fazie 1 (ponieważ wymagają Twoich kluczy API, kont chmurowych GPU albo uruchomionego lokalnie Dockera). **Żaden wynik z tej listy nie został zmyślony w lekcjach** — każda lekcja ma wyraźny blok `[TODO: LIVE-API]` lub `[TODO: DOCKER]`, a cała logika kodu została zweryfikowana na żywo lokalnie (`uv`, `ruff`, `mypy --strict`, `pytest`, `respx`, `TestModel`, testy mutacyjne).

## Wymagane konta / zasoby na Fazę 2

- **Docker Engine / OrbStack / Colima** (lokalnie, \$0) — uruchomienie `docker-compose.yml` (Postgres `pgvector`, Qdrant, Redis, Langfuse), test kontenera sandboxa (Moduł 10) i build `Dockerfile` (Moduły 15 i 17).
- **OpenAI API** (`OPENAI_API_KEY`) — ok. \$5–\$8 na wszystkie testy Fazy 2 (w tym Responses API i 1 zadanie Fine-Tuning API).
- **Anthropic API** (`ANTHROPIC_API_KEY`) — ok. \$3–\$5 (Messages API, Prompt Caching, Extended Thinking, agenci).
- **Google Gemini API** (`GEMINI_API_KEY`) — ok. \$1–\$3 (część mieści się w free tier / niskich stawkach Flash).
- **Cohere API** (`COHERE_API_KEY`, opcjonalnie) — trial / < \$1 na test `Cohere Rerank`.
- **Modal lub RunPod** (`MODAL_TOKEN_ID` / `RUNPOD_API_KEY`) — ok. \$5–\$10 na 1 krótki trening LoRA i 1 benchmark `vLLM` na GPU.

## Lista zadań do uruchomienia w Fazie 2

| ID | Moduł / Lekcja | Typ | Wymagane zasoby | Dokładna komenda (z katalogu projektu) | Szacowany koszt | Status |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `DOCK-00` | Moduł 0 — Infrastruktura lokalna | `[TODO: DOCKER]` | Docker / OrbStack / Colima | `docker compose up -d postgres qdrant redis && docker compose ps` | \$0 | Oczekuje |
| `API-04-01` | Moduł 4, L1 — Multi-Provider Live (OpenAI Responses + Anthropic + Gemini) | `[TODO: LIVE-API]` | `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY` | `cd 04-frontier-api-multi-provider/code/01-multi-provider` (wywołanie live 3 SDK + pomiar TTFT) | ~\$0,02 | Oczekuje |
| `API-04-02` | Moduł 4, L2 — Pomiar trafienia Prompt Cache na żywo | `[TODO: LIVE-API]` | `ANTHROPIC_API_KEY`, `OPENAI_API_KEY` | `cd 04-frontier-api-multi-provider/code/01-multi-provider` (2 wywołania z prefiksem > 1500 tok) | ~\$0,03 | Oczekuje |
| `API-05-01` | Moduł 5, L2 — Benchmark Structured Outputs i Reasoning Effort | `[TODO: LIVE-API]` | `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY` | `cd 05-context-engineering-i-structured-outputs/code/02-structured-outputs` | ~\$0,05 | Oczekuje |
| `API-06-01` | Moduł 6, L2 — RAG Recall@5 na embeddingach chmurowych + Cohere Rerank + Docker Qdrant | `[TODO: LIVE-API]` | `OPENAI_API_KEY`, `COHERE_API_KEY`, Docker | `cd 06-produkcyjny-rag/code/02-qdrant-i-rerank` | ~\$0,05 | Oczekuje |
| `API-07-01` | Moduł 7, L2–L3 — Enterprise Text-to-SQL & Agentic RAG E2E | `[TODO: LIVE-API]` | `OPENAI_API_KEY` lub `ANTHROPIC_API_KEY` | `cd 07-enterprise-rag-rbac-sql/code/02-bezpieczny-text-to-sql` | ~\$0,03 | Oczekuje |
| `API-08-01` | Moduł 8, L2 — Live Tool Use + HITL na 3 dostawcach Frontier | `[TODO: LIVE-API]` | `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY` | `cd 08-wzorce-agentowe-i-tool-use/code/02-tool-use-i-hitl` | ~\$0,04 | Oczekuje |
| `API-09-01` | Moduł 9, L2–L3 — Porównanie PydanticAI i LangGraph na żywo na 3 dostawcach | `[TODO: LIVE-API]` | `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY` | `cd 09-mcp-pydanticai-langgraph/code/02-pydanticai-agent` | ~\$0,05 | Oczekuje |
| `DOCK-10` | Moduł 10, L3 — Wykonanie izolowanego sandboxa Docker (`--network=none --read-only`) | `[TODO: DOCKER]` | Docker / OrbStack / Colima | `docker run --rm --network=none --read-only --cap-drop=ALL --user=65534:65534 python:3.12-slim python -I -c "print(2+2)"` | \$0 | Oczekuje |
| `API-11-01` | Moduł 11, L1–L3 — Langfuse OTLP + Live LLM-as-a-Judge + kalibracja `kappa` i `pass^k` | `[TODO: LIVE-API]` | `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, Docker | `docker compose --profile observability up -d` + uruchomienie OTLP i sędziego | ~\$0,15 | Oczekuje |
| `API-12-01` | Moduł 12, L1 — Red-teaming Indirect Prompt Injection na żywo na Frontier API | `[TODO: LIVE-API]` | `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY` | `cd 12-bezpieczenstwo-i-guardrails/code/01-owasp-i-guardrails` | ~\$0,05 | Oczekuje |
| `API-13-01` | Moduł 13, L2 — Realny trening SFT (OpenAI API) lub LoRA (Modal GPU) + Evals przed/po | `[TODO: LIVE-API]` | `OPENAI_API_KEY` lub `MODAL_TOKEN_ID` | `cd 13-finetuning-destylacja-chmura/code/02-sft-dpo-walidator` | ~\$2–\$5 | Oczekuje |
| `API-14-01` | Moduł 14, L1 — Benchmark `vLLM` na GPU (L4/A10G) przy współbieżności 1, 10 i 50 | `[TODO: LIVE-API]` | `MODAL_TOKEN_ID` lub `RUNPOD_API_KEY` | `cd 14-serving-vllm-i-finops/code/01-vllm-load-tester` | ~\$1–\$2 | Oczekuje |
| `DOCK-15` | Moduł 15, L2 — Build i test multi-stage `Dockerfile` (`/healthz`, `/readyz`) | `[TODO: DOCKER]` | Docker / OrbStack / Colima | `cd 15-cloud-ai-gateway-i-deployment/code/02-prod-deployment && docker build -t prod-ai-service .` | \$0 | Oczekuje |
| `API-16-01` | Moduł 16, L1 — Ekstrakcja Vision API ze skanu faktury PNG + `FakturaVision` | `[TODO: LIVE-API]` | `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY` | `cd 16-multimodal-i-voice-agents/code/01-vision-faktury` | ~\$0,03 | Oczekuje |
| `API-16-02` | Moduł 16, L2 — Sesja głosowa OpenAI Realtime / Gemini Live + pomiar *barge-in* | `[TODO: LIVE-API]` | `OPENAI_API_KEY` lub `GEMINI_API_KEY` | `cd 16-multimodal-i-voice-agents/code/02-realtime-voice-ws` | ~\$0,20 | Oczekuje |
| `API-17-01` | Moduł 17 — Projekt Flagowy v2 E2E (`AdapterLiveAIGateway` + `Dockerfile` + Langfuse OTLP) | `[TODO: LIVE-API]` | `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, Docker | `cd 17-projekt-flagowy-enterprise-copilot/code/enterprise-copilot-platform && docker build -t enterprise-copilot .` | ~\$0,15 | Oczekuje |
