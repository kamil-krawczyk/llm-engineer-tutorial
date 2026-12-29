# Moduł 10: Harness Engineering, Multi-Agent, Pamięć Warstwowa, Durable Execution i Sandboxing

Współczesna rola **Applied AI Engineer / AI Engineer** wykracza daleko poza jednorazowe wywołanie API. O niezawodności długodziałających agentów (kodujących, analitycznych, operacyjnych) decyduje dziś **Harness** (*Agent = Model + Harness*): jak zarządzasz rosnącym oknem kontekstowym (offloading i kompakcja), jak izolujesz kontekst w systemach wieloagentowych (subagenci + protokół **A2A**), jak przechowujesz wielowarstwową pamięć oraz jak zapewniasz **Durable Execution** (odporność na restart w połowie zadania) i prawdziwą izolację kodu w piaskownicy **Docker / mikro-VM**.

## Spis lekcji

1. [Harness Engineering i Context Engineering dla pętli agentowych (Offloading, Compaction, Progressive Disclosure)](01-harness-engineering-i-kompakcja-kontekstu.md)
2. [Orkiestracja wieloagentowa (subagenci, izolacja kontekstu, budżet, `trace_id`) i protokół A2A](02-multi-agent-subagenci-i-protokol-a2a.md)
3. [Pamięć warstwowa, Durable Execution (wzorzec Temporal) i realny Sandboxing kontenerowy](03-pamiec-warstwowa-durable-execution-i-sandboxing.md)

## Tabela pokrycia planu

| Punkt planu (Moduł 10) | Lekcja i sekcja |
| :--- | :--- |
| 10.1 Harness Engineering (`AGENTS.md`, deterministyczne sensory), Tool Output Offloading, Context Compaction i Progressive Disclosure | [Lekcja 1 — sekcje 1 i 2](01-harness-engineering-i-kompakcja-kontekstu.md#1-agent--model--harness-dlaczego-otoczenie-wygrywa-z-promptem) |
| 10.2 Multi-Agent Orchestration (subagenci, izolacja kontekstu, budżet USD, propagacja `trace_id`) oraz protokół A2A vs MCP | [Lekcja 2 — sekcje 1 i 2](02-multi-agent-subagenci-i-protokol-a2a.md#1-kiedy-subagenci-naprawdę-pomagają-a-kiedy-szkodzą) |
| 10.3 Pamięć warstwowa (working/episodic/semantic + TTL), Durable Execution (dziennik aktywności) oraz Docker/E2B Sandboxing + test obejścia blacklisty | [Lekcja 3 — sekcje 1, 2 i 3](03-pamiec-warstwowa-durable-execution-i-sandboxing.md#1-pamięć-warstwowa-working-episodic-semantic) |

## Weryfikacja modułu (100% na żywo)

```bash
cd llm-engineer-tutorial
nix-shell shell.nix --run '
  for d in 01-harness-i-kompakcja 02-multi-agent-a2a 03-pamiec-durable-sandbox; do
    (cd 10-harness-multi-agent-pamiec-i-durable-execution/code/$d && uv sync && uv run ruff check . && uv run mypy . && uv run pytest -v) || exit 1
  done
'
```

Dzienniki weryfikacji:
- [weryfikacja/01-harness-engineering-i-kompakcja-kontekstu.md](weryfikacja/01-harness-engineering-i-kompakcja-kontekstu.md)
- [weryfikacja/02-multi-agent-subagenci-i-protokol-a2a.md](weryfikacja/02-multi-agent-subagenci-i-protokol-a2a.md)
- [weryfikacja/03-pamiec-warstwowa-durable-execution-i-sandboxing.md](weryfikacja/03-pamiec-warstwowa-durable-execution-i-sandboxing.md)

---

[← Moduł 9: MCP, PydanticAI i LangGraph](../09-mcp-pydanticai-langgraph/README.md) | [Moduł 11: Obserwowalność i Evals →](../11-evals-i-obserwowalnosc/README.md) | [Spis treści kursu](../README.md)
