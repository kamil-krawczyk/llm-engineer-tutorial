# Moduł 11: Obserwowalność (`Langfuse` + OpenTelemetry) i Systematyczne Evals w CI/CD

Ten moduł wprowadza praktykę, która w realnej pracy odróżnia inżyniera systemów AI od autora prototypów: **mierzalność każdego kroku** (tracing OpenTelemetry / Langfuse) oraz **automatyczne bramki jakości w CI/CD** (Evals), które blokują regresję promptu, wyszukiwania RAG lub nagły skok kosztów jeszcze przed wdrożeniem na produkcję.

## Spis lekcji

1. [01. Tracing OpenTelemetry, Langfuse i Error Analysis](01-tracing-opentelemetry-langfuse-i-error-analysis.md)
2. [02. Metryki RAG, Cohen's kappa dla LLM-as-a-Judge i Eval Gate w CI/CD](02-metryki-rag-cohens-kappa-i-ci-eval-gate.md)
3. [03. Ewaluacja agentów: Trajectory Evaluation, `pass@k` vs `pass^k` i Multi-Turn User Simulator](03-ewaluacja-agentow-trajektorie-pass-k-i-user-simulator.md)

## Tabela pokrycia planu

| Punkt planu (Moduł 11) | Lekcja i sekcja |
| :--- | :--- |
| Tracing i obserwowalność (`Langfuse` self-hosted + OpenTelemetry, spany, tokeny, koszty, sesje) | [Lekcja 1, sekcje 1–3](01-tracing-opentelemetry-langfuse-i-error-analysis.md#1-dlaczego-zwykłe-logi-nie-wystarczają-w-systemach-llm) |
| Error Analysis, Golden Datasets (50–100 przypadków) i taksonomia trybów awarii | [Lekcja 1, sekcja 4](01-tracing-opentelemetry-langfuse-i-error-analysis.md#4-error-analysis-i-budowa-golden-dataset) |
| Gradery deterministyczne i metryki RAG (`Recall@k`, `MRR`, `Faithfulness`, `Answer Relevance`) | [Lekcja 2, sekcje 1–2](02-metryki-rag-cohens-kappa-i-ci-eval-gate.md#1-hierarchia-graderów-i-metryki-rag-z-ręki) |
| Kalibrowany LLM-as-a-Judge, biasy i zgodność z człowiekiem (*Cohen's kappa*) | [Lekcja 2, sekcja 3](02-metryki-rag-cohens-kappa-i-ci-eval-gate.md#3-llm-as-a-judge-biasy-i-kalibracja-cohens-kappa) |
| Eval Gate w CI/CD (GitHub Actions + runner blokujący regresję i skok kosztu) | [Lekcja 2, sekcja 4](02-metryki-rag-cohens-kappa-i-ci-eval-gate.md#4-eval-gate-w-cicd-i-regresja-kosztu) |
| Agent Evals (Trajectory Evaluation, `pass@k` vs `pass^k`, Multi-Turn User Simulator, `pydantic-evals`) | [Lekcja 3, sekcje 1–2](03-ewaluacja-agentow-trajektorie-pass-k-i-user-simulator.md#1-trajectory-evaluation-i-pułapka-passk-vs-passk) |

## Kod i weryfikacja

- [code/01-tracing-otel/](code/01-tracing-otel/) — drzewo spanów OpenTelemetry (`InMemorySpanExporter`), konwencje GenAI, taksonomia błędów (`pytest`, `ruff`, `mypy --strict`, test mutacyjny).
- [code/02-evals-i-ci-gate/](code/02-evals-i-ci-gate/) — ręczna implementacja `Recall@k`, `MRR`, *Cohen's kappa* oraz bramka CI/CD (`pytest`, `ruff`, `mypy --strict`, test mutacyjny).
- [code/03-agent-evals/](code/03-agent-evals/) — ocena trajektorii agenta, `pass@k` vs `pass^k` oraz Multi-Turn User Simulator (`pytest`, `ruff`, `mypy --strict`).
- Dzienniki weryfikacji: [weryfikacja/01-tracing-opentelemetry-langfuse-i-error-analysis.md](weryfikacja/01-tracing-opentelemetry-langfuse-i-error-analysis.md), [weryfikacja/02-metryki-rag-cohens-kappa-i-ci-eval-gate.md](weryfikacja/02-metryki-rag-cohens-kappa-i-ci-eval-gate.md), [weryfikacja/03-ewaluacja-agentow-trajektorie-pass-k-i-user-simulator.md](weryfikacja/03-ewaluacja-agentow-trajektorie-pass-k-i-user-simulator.md).

---

Poprzedni moduł: [Moduł 10: Harness Engineering, Multi-Agent i Durable Execution](../10-harness-multi-agent-pamiec-i-durable-execution/README.md) | Następny moduł: [Moduł 12: Bezpieczeństwo i Guardrails](../12-bezpieczenstwo-i-guardrails/README.md) | [Spis treści](../README.md)
