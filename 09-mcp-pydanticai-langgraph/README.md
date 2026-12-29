# Moduł 9: MCP (Model Context Protocol v2), `PydanticAI` i `LangGraph`

W Module 8 napisałeś pętlę agenta z ręki w czystym Pythonie. Teraz przechodzisz na **trzy najważniejsze standardy produkcyjne współczesnego ekosystemu agentowego**: otwarty protokół narzędzi **MCP** (`mcp 2.4.1`, JSON-RPC 2.0 po `stdio` i `Streamable HTTP` z autoryzacją poza kontekstem LLM oraz ochroną przed Tool Poisoning / Rug Pull), w pełni typowany framework **`PydanticAI`** (`RunContext[Deps]`, DI, `TestModel`/`FunctionModel`) oraz stanowy orkiestrator grafów **`LangGraph`** z trwałym checkpointerem (`SqliteSaver` / `AsyncPostgresSaver`) i wielodniowym `interrupt()` / `Command(resume=...)` HITL.

## Spis lekcji

1. [MCP (Model Context Protocol v2): serwer, autoryzacja poza LLM i obrona przed Tool Poisoning](01-mcp-serwer-i-klient.md)
2. [Produkcyjny agent w `PydanticAI` (`RunContext`, DI, RBAC i testy za \$0)](02-agent-w-pydanticai.md)
3. [Ten sam agent w `LangGraph`: trwały checkpointing (`SqliteSaver` / `PostgresSaver`) i `interrupt()` HITL](03-langgraph-pamiec-i-sandboxing.md)

## Tabela pokrycia planu

| Punkt planu (Moduł 9) | Lekcja i sekcja |
| :--- | :--- |
| 9.1 MCP v2: Tools, Resources, Prompts, `stdio` / `Streamable HTTP`, autoryzacja poza kontekstem LLM (OAuth 2.1) i Tool Pinning | [Lekcja 1 — sekcje 1, 2 i 3](01-mcp-serwer-i-klient.md#1-architektura-mcp-problem-nm-i-trzy-prymitywy-protokołu) |
| 9.2 Agent w `PydanticAI`: `RunContext[Deps]`, Dependency Injection, RBAC, `TestModel` / `FunctionModel` | [Lekcja 2 — sekcje 1, 2 i 3](02-agent-w-pydanticai.md#1-dlaczego-pydanticai-wygrywa-typowaniem-i-wstrzykiwaniem-zależności) |
| 9.3 Agent w `LangGraph`: `StateGraph`, trwały `SqliteSaver` / `AsyncPostgresSaver` (przeżycie restartu), `interrupt()` / `Command(resume=...)` | [Lekcja 3 — sekcje 1 i 2](03-langgraph-pamiec-i-sandboxing.md#1-kiedy-langgraph-zamiast-pydanticai-stan-grafu-i-trwały-checkpointing) |

## Weryfikacja modułu (Faza 1 na żywo + Faza 2 `[TODO: LIVE-API]`)

```bash
cd llm-engineer-tutorial
nix-shell shell.nix --run '
  for d in 01-mcp-serwer-klient 02-pydanticai-agent 03-langgraph-i-pamiec; do
    (cd 09-mcp-pydanticai-langgraph/code/$d && uv sync && uv run ruff check . && uv run mypy . && uv run pytest -v) || exit 1
  done
'
```

Dzienniki weryfikacji:
- [weryfikacja/01-mcp-serwer-i-klient.md](weryfikacja/01-mcp-serwer-i-klient.md)
- [weryfikacja/02-agent-w-pydanticai.md](weryfikacja/02-agent-w-pydanticai.md)
- [weryfikacja/03-langgraph-pamiec-i-sandboxing.md](weryfikacja/03-langgraph-pamiec-i-sandboxing.md)

---

[← Moduł 8: Wzorce agentowe i Tool Use](../08-wzorce-agentowe-i-tool-use/README.md) | [Moduł 10: Harness Engineering, Multi-Agent i Durable Execution →](../10-harness-multi-agent-pamiec-i-durable-execution/README.md) | [Spis treści kursu](../README.md)
