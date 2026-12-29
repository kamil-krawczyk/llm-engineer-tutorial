# Moduł 13: Fine-tuning w chmurze, Destylacja (Frontier → Cheap/Fast) i DPO / GRPO

Ten moduł odpowiada na jedno z najczęstszych pytań na rozmowach Mid/Senior: **kiedy fine-tuning naprawdę ma sens biznesowy i techniczny** (zamiast promptowania lub RAG), jak zdestylować drogiego nauczyciela Frontier do 15–20× tańszego ucznia, jak chronić zbiory przed *data leakage* oraz jak przygotować zadania **SFT / LoRA** i **DPO / GRPO** dla OpenAI Fine-Tuning API oraz GPU w chmurze (**Modal / RunPod**).

## Spis lekcji

1. [01. Ekonomia destylacji i pipeline danych bez data leakage](01-ekonomia-destylacji-i-pipeline-danych-bez-leakage.md)
2. [02. SFT / LoRA, DPO / GRPO oraz zadania w OpenAI Fine-Tuning API i Modal](02-sft-lora-dpo-openai-i-modal.md)

## Tabela pokrycia planu

| Punkt planu (Moduł 13) | Lekcja i sekcja |
| :--- | :--- |
| Matematyka opłacalności i destylacja (Frontier teacher → cheap/fast student, 10–20× taniej) | [Lekcja 1, sekcje 1–2](01-ekonomia-destylacji-i-pipeline-danych-bez-leakage.md#1-kiedy-fine-tuning-ma-sens-a-kiedy-przepala-budżet) |
| Pipeline danych syntetycznych, filtracja jakościowa, deduplikacja i wykrywanie *data leakage* | [Lekcja 1, sekcje 3–4](01-ekonomia-destylacji-i-pipeline-danych-bez-leakage.md#3-pipeline-danych-syntetycznych-deduplikacja-i-detekcja-data-leakage) |
| SFT / LoRA oraz alignment (DPO / GRPO / RFT), walidacja JSONL pod OpenAI API i Modal/RunPod | [Lekcja 2, sekcje 1–3](02-sft-lora-dpo-openai-i-modal.md#1-jak-działa-sft-lora-dpo-oraz-grpo--rft-pod-spodem) |
| Ewaluacja przed vs po na Golden Dataset z Modułu 11 | [Lekcja 2, sekcja 4](02-sft-lora-dpo-openai-i-modal.md#4-ewaluacja-przed-vs-po-na-golden-dataset) |

## Kod i weryfikacja

- [code/01-destylacja-i-dataset/](code/01-destylacja-i-dataset/) — kalkulator ROI destylacji, filtracja JSON, deduplikacja SHA-256 i detektor *data leakage* (3-gram Jaccard) + test mutacyjny.
- [code/02-sft-dpo-walidator/](code/02-sft-dpo-walidator/) — walidator `Pydantic v2` plików JSONL dla OpenAI SFT API oraz par preferencji DPO + test mutacyjny.
- Dzienniki weryfikacji: [weryfikacja/01-ekonomia-destylacji-i-pipeline-danych-bez-leakage.md](weryfikacja/01-ekonomia-destylacji-i-pipeline-danych-bez-leakage.md), [weryfikacja/02-sft-lora-dpo-openai-i-modal.md](weryfikacja/02-sft-lora-dpo-openai-i-modal.md).

---

Poprzedni moduł: [Moduł 12: Bezpieczeństwo i Guardrails](../12-bezpieczenstwo-i-guardrails/README.md) | Następny moduł: [Moduł 14: Serving vLLM i FinOps](../14-serving-vllm-i-finops/README.md) | [Spis treści](../README.md)
