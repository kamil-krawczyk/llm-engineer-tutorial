# Moduł 15: Chmura Enterprise (Bedrock / Vertex / Azure), AI Gateway i Produkcyjny Deployment

W realnych ofertach na stanowisko **Applied AI Engineer / AI Engineer** (szczególnie w Europie i u klientów B2B) samo wywołanie `api.openai.com` z laptopa nie wystarcza. System musi działać w **regionach UE** na infrastrukturze **AWS Bedrock**, **GCP Vertex AI** lub **Azure AI Foundry**, mieć centralną bramę **AI Gateway (`LiteLLM Proxy`)** z budżetami per zespół oraz być spakowany w bezpieczny **multi-stage `Dockerfile` z `uv`**, sondami `/healthz` i `/readyz`, **graceful shutdown** dla otwartych strumieni SSE oraz potokiem **GitHub Actions CI/CD**.

## Spis lekcji

1. [01. Chmura Enterprise (AWS Bedrock, GCP Vertex AI, Azure Foundry) i AI Gateway (`LiteLLM Proxy`)](01-chmura-enterprise-bedrock-vertex-azure-i-ai-gateway.md)
2. [02. Produkcyjny Deployment: multi-stage `Dockerfile` z `uv`, `/healthz`/`/readyz`, Graceful Shutdown i CI/CD](02-dockerfile-uv-healthchecks-graceful-shutdown-i-cicd.md)

## Tabela pokrycia planu

| Punkt planu (Moduł 15) | Lekcja i sekcja |
| :--- | :--- |
| 15.1 AWS Bedrock, GCP Vertex AI, Azure AI Foundry (IAM/OIDC, rezydencja UE, ZDR, TPM/RPM) i AI Gateway (`LiteLLM Proxy`) | [Lekcja 1, sekcje 1–2](01-chmura-enterprise-bedrock-vertex-azure-i-ai-gateway.md#1-aws-bedrock-gcp-vertex-ai-i-azure-ai-foundry--porównanie-inżynierskie) |
| 15.2 Produkcyjny `FastAPI`: `/healthz`, `/readyz`, `draining` / graceful shutdown dla SSE, multi-stage `Dockerfile` z `uv` i GitHub Actions | [Lekcja 2, sekcje 1–3](02-dockerfile-uv-healthchecks-graceful-shutdown-i-cicd.md#1-dlaczego-domyślny-kontener-pythona-urywa-strumienie-ai-podczas-wdrożenia) |

## Kod i weryfikacja

- [code/01-cloud-i-gateway/](code/01-cloud-i-gateway/) — walidator rezydencji danych UE dla Bedrock/Vertex/Azure oraz generator `litellm_config.yaml` (`pytest`, `ruff`, `mypy --strict`).
- [code/02-prod-deployment/](code/02-prod-deployment/) — aplikacja `FastAPI` z `/healthz`, `/readyz` i `draining` SSE + produkcyjny `Dockerfile` multi-stage z `uv` (`pytest`, `ruff`, `mypy --strict`).
- Dzienniki weryfikacji: [weryfikacja/01-chmura-enterprise-bedrock-vertex-azure-i-ai-gateway.md](weryfikacja/01-chmura-enterprise-bedrock-vertex-azure-i-ai-gateway.md), [weryfikacja/02-dockerfile-uv-healthchecks-graceful-shutdown-i-cicd.md](weryfikacja/02-dockerfile-uv-healthchecks-graceful-shutdown-i-cicd.md).

---

Poprzedni moduł: [Moduł 14: Serving vLLM i FinOps](../14-serving-vllm-i-finops/README.md) | Następny moduł: [Moduł 16: Multimodal i Voice Agents](../16-multimodal-i-voice-agents/README.md) | [Spis treści](../README.md)
