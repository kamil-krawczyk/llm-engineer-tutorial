# Moduł 8: Wzorce Agentowe vs Deterministyczne Workflow, Tool Use i Human-in-the-Loop

Zanim w Module 9 weźmiesz do ręki gotowe frameworki (`PydanticAI` i `LangGraph`), musisz opanować dwie rzeczy: po pierwsze, **kiedy w ogóle nie budować autonomicznego agenta** (bo deterministyczny workflow w czystym Pythonie jest tańszy, szybszy i 3× bardziej niezawodny), a po drugie — **jak działa pętla Tool Use pod spodem**, zanim jakikolwiek framework ukryje ją przed Tobą. Budujesz tu od podstaw wzorce produkcyjne (Routing, Parallelization, Evaluator-Optimizer) oraz kompletną pętlę narzędziową z walidacją argumentów, kluczami idempotentności, twardymi limitami kroków i budżetu oraz pauzą **Human-in-the-Loop (HITL)**.

## Spis lekcji

1. [Kiedy Workflow, a kiedy Agent: 5 produkcyjnych wzorców w czystym Pythonie](01-wzorce-workflow-vs-agenty.md)
2. [Niezawodna pętla Tool Use od zera: walidacja, idempotentność, budżet i Human-in-the-Loop](02-petla-tool-use-budzet-i-hitl.md)

## Tabela pokrycia planu

| Punkt planu (`PLAN_TUTORIALI_LLM_ENGINEER.md`) | Lekcja i sekcja |
| :--- | :--- |
| 8.1 Kiedy Workflow, a kiedy Agent: 5 wzorców produkcyjnych w czystym Pythonie (`asyncio` + `Pydantic v2`) | [Lekcja 1 — sekcje 1, 2 i 3](01-wzorce-workflow-vs-agenty.md#1-matematyka-niezawodności-dlaczego-workflow-wygrywa-w-80-projektów) |
| 8.2 Niezawodny Tool Use: projektowanie opisów, walidacja argumentów, błędy naprawcze i idempotentność | [Lekcja 2 — sekcje 1 i 2](02-petla-tool-use-budzet-i-hitl.md#1-jak-działa-pętla-tool-use-pod-spodem-i-dlaczego-opisy-narzędzi-decydują-o-jakości) |
| 8.3 Kontrola ryzyka w autonomii: `max_steps`, `max_cost_usd` i Human-in-the-Loop (HITL) | [Lekcja 2 — sekcje 2 i 3](02-petla-tool-use-budzet-i-hitl.md#2-idempotentność-bezpieczniki-budżetu-i-pauza-human-in-the-loop) |

## Weryfikacja modułu (Faza 1 na żywo + Faza 2 `[TODO: LIVE-API]`)

```bash
cd llm-engineer-tutorial
nix-shell shell.nix --run '
  for d in 01-wzorce-workflow 02-tool-use-i-hitl; do
    (cd 08-wzorce-agentowe-i-tool-use/code/$d && uv sync && uv run ruff check . && uv run mypy . && uv run pytest -v) || exit 1
  done
'
```

Dzienniki weryfikacji:
- [weryfikacja/01-wzorce-workflow-vs-agenty.md](weryfikacja/01-wzorce-workflow-vs-agenty.md)
- [weryfikacja/02-petla-tool-use-budzet-i-hitl.md](weryfikacja/02-petla-tool-use-budzet-i-hitl.md)

---

[← Moduł 7: Enterprise RAG, RBAC i Text-to-SQL](../07-enterprise-rag-rbac-sql/README.md) | [Spis treści kursu](../README.md)
