# Moduł 14: Produkcyjny Serving Open-Weight (`vLLM` / `SGLang`) i FinOps

Ten moduł uczy, jak działa nowoczesny silnik inferencji GPU pod dziesiątki równoległych użytkowników (**PagedAttention**, **Continuous Batching**, **Prefix Caching**, kwantyzacja **FP8 / AWQ**), jak mierzyć realną wydajność (**TTFT**, **ITL**, **tok/s**) w `asyncio` oraz jak ciąć rachunki w skali dzięki **Semantic Cache (Redis)**, limitom tokenów per najemca i analizie **Build vs Buy TCO**.

## Spis lekcji

1. [01. vLLM / SGLang pod spodem: PagedAttention, Continuous Batching i load-testing](01-vllm-pagedattention-continuous-batching-i-load-test.md)
2. [02. Semantic Cache, Multi-Tenant Rate Limiting i FinOps Build vs Buy TCO](02-semantic-cache-rate-limiting-i-finops-tco.md)

## Tabela pokrycia planu

| Punkt planu (Moduł 14) | Lekcja i sekcja |
| :--- | :--- |
| Nowoczesny serwer inferencji: PagedAttention, Continuous Batching, Prefix Caching, FP8/AWQ | [Lekcja 1, sekcje 1–2](01-vllm-pagedattention-continuous-batching-i-load-test.md#1-pagedattention-continuous-batching-i-prefix-caching-pod-spodem) |
| Wdrożenie `vLLM`/`SGLang` i testy obciążeniowe TTFT, ITL, throughput (`asyncio` + `httpx`) | [Lekcja 1, sekcje 2–3](01-vllm-pagedattention-continuous-batching-i-load-test.md#2-wdrożenie-vllm-i-skrypt-obciążeniowy-ttft--itl--toks) |
| Semantic Caching (Redis + próg kosinusowy), multi-tenant rate limiting, kalkulator Build vs Buy TCO | [Lekcja 2, sekcje 1–3](02-semantic-cache-rate-limiting-i-finops-tco.md#1-semantic-cache-i-ochrona-przed-fałszywymi-trafieniami) |

## Kod i weryfikacja

- [code/01-vllm-load-tester/](code/01-vllm-load-tester/) — asynchroniczny load-tester SSE (`httpx`, `asyncio.Semaphore`) liczący `p50`/`p95` TTFT, ITL i throughput `tok/s` + test mutacyjny.
- [code/02-semantic-cache-i-finops/](code/02-semantic-cache-i-finops/) — `SemanticCache` (wektoryzacja `numpy`, kosinus, TTL), `MultiTenantTokenLimiter` oraz `porownaj_build_vs_buy_tco` + test mutacyjny.
- Dzienniki weryfikacji: [weryfikacja/01-vllm-pagedattention-continuous-batching-i-load-test.md](weryfikacja/01-vllm-pagedattention-continuous-batching-i-load-test.md), [weryfikacja/02-semantic-cache-rate-limiting-i-finops-tco.md](weryfikacja/02-semantic-cache-rate-limiting-i-finops-tco.md).

---

Poprzedni moduł: [Moduł 13: Fine-tuning i Destylacja](../13-finetuning-destylacja-chmura/README.md) | Następny moduł: [Moduł 15: Chmura Enterprise, AI Gateway i Deployment](../15-cloud-ai-gateway-i-deployment/README.md) | [Spis treści](../README.md)
