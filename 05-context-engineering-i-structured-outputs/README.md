# Moduł 5: Context Engineering, modele rozumujące (Reasoning) i niezawodne Structured Outputs

Ten moduł zamienia pracę z tekstem wysyłanym i odbieranym z LLM z intuicyjnego „prompt hackingu” w ścisłą inżynierię oprogramowania. Zamiast sklejać napisy przez `f"{system}\n{docs}\n{question}"` i modlić się o poprawny JSON, budujesz deterministyczny silnik składania kontekstu w twardym budżecie tokenów z izolacją danych niezaufanych, wersjonowany rejestr szablonów `Jinja2`, świadome zarządzanie budżetem modeli rozumujących (*Reasoning Models*) oraz w 100% niezawodne *Structured Outputs* z obsługą ucięć i odmów.

## Spis lekcji

1. [Context Engineering: izolacja danych niezaufanych, budżet tokenów i rejestr szablonów `Jinja2`](01-context-engineering-i-wersjonowanie-promptow.md)
2. [Modele rozumujące (*Reasoning Models*) i 100% niezawodne Structured Outputs](02-reasoning-models-i-structured-outputs.md)

## Tabela pokrycia planu

| Punkt planu (`PLAN_TUTORIALI_LLM_ENGINEER.md`) | Lekcja i sekcja |
| :--- | :--- |
| 5.1 Context Engineering: hierarchia instrukcji, izolacja XML/JSON, dynamiczne składanie z budżetem tokenów, wersjonowanie Jinja2 | [Lekcja 1 — sekcje 1, 2 i 3](01-context-engineering-i-wersjonowanie-promptow.md#1-dlaczego-context-engineering-zastąpił-prompt-engineering) |
| 5.2 Modele rozumujące (`reasoning_effort`, `thinking` budget, `thinking_config`), koszt tokenów myślenia i kiedy nie włączać | [Lekcja 2 — sekcja 1](02-reasoning-models-i-structured-outputs.md#1-modele-rozumujące-jak-działają-tokeny-myślenia-i-kiedy-przepalają-budżet) |
| 5.3 Niezawodne Structured Outputs: `Pydantic v2` u 3 dostawców, kolejność pól (`uzasadnienie` przed `decyzja`), `Literal`/`None`, obsługa `length` i `refusal` | [Lekcja 2 — sekcje 2, 3 i 4](02-reasoning-models-i-structured-outputs.md#2-jak-działa-constrained-decoding-i-dlaczego-kolejność-pól-ma-znaczenie) |

## Weryfikacja modułu (Faza 1 na żywo + Faza 2 `[TODO: LIVE-API]`)

```bash
cd llm-engineer-tutorial
nix-shell shell.nix --run '
  for d in 01-context-engineering 02-structured-outputs; do
    (cd 05-context-engineering-i-structured-outputs/code/$d && uv sync && uv run ruff check . && uv run mypy . && uv run pytest -v) || exit 1
  done
'
```

Dzienniki weryfikacji:
- [weryfikacja/01-context-engineering-i-wersjonowanie-promptow.md](weryfikacja/01-context-engineering-i-wersjonowanie-promptow.md)
- [weryfikacja/02-reasoning-models-i-structured-outputs.md](weryfikacja/02-reasoning-models-i-structured-outputs.md)

---

[← Moduł 4: Frontier API i Multi-Provider Routing](../04-frontier-api-multi-provider/README.md) | [Spis treści kursu](../README.md)
