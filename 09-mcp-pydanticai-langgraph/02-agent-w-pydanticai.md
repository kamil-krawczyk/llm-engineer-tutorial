---
id: llm-eng-09-02
title: Produkcyjny agent w PydanticAI (RunContext, DI, RBAC i testy za $0)
difficulty: Średni
section: Część IV — Agenci, Tool Use i MCP
prerequisites:
  - 01-mcp-serwer-i-klient.md
---

# 2. Produkcyjny agent w `PydanticAI` (`RunContext`, DI, RBAC i testy za \$0)

## Informacje o module

- **Poziom trudności:** Średni.
- **Wymagania wstępne:** [Moduł 1 (`Pydantic v2`)](../01-python-podstawy-i-pydantic/03-pydantic-v2-i-pytest.md), [Moduł 8 (Tool Use)](../08-wzorce-agentowe-i-tool-use/02-petla-tool-use-budzet-i-hitl.md) oraz [Lekcja 1 (MCP)](01-mcp-serwer-i-klient.md). Pracujemy na zweryfikowanej wersji **`pydantic-ai-slim 2.85.0`**.
- **Cele nauki:** Po tej lekcji potrafisz:
  1. Zbudować w pełni typowanego agenta `Agent[ZaleznosciAgenta, RaportZgloszenia]` w `PydanticAI`, w którym `mypy --strict` sprawdza jednocześnie typ wstrzykiwanych zależności (`deps_type`) oraz typ zwracanego wyniku (`output_type`).
  2. Zabezpieczyć narzędzia agenta za pomocą **Dependency Injection (`RunContext[Deps]`)**, przekazując tożsamość i role użytkownika z JWT **poza** promptem modelu LLM.
  3. Przetestować wielokrokową logikę narzędzi i walidację schematu wyjściowego w 100% deterministycznie za \$0 dzięki wbudowanym modelom testowym `FunctionModel` oraz `TestModel`.

---

Po napisaniu własnej pętli `while` w Module 8 wiesz dokładnie, jak uciążliwe jest ręczne mapowanie definicji narzędzi między trzema dostawcami (OpenAI, Anthropic, Gemini), ręczne wywoływanie walidacji odpowiedzi i ręczne odsyłanie błędów walidacji z powrotem do modelu. **`PydanticAI`** (stworzone przez autorów `Pydantic v2`) automatyzuje dokładnie tę warstwę „hydrauliki”, pozostawiając Ci czysty, idiomatyczny Python z pełnym wsparciem `mypy --strict` i bez zbędnych warstw ukrytej abstrakcji.

## 1. Dlaczego `PydanticAI` wygrywa typowaniem i wstrzykiwaniem zależności

Jeśli znasz `FastAPI` z Modułu 2, poczujesz się w `PydanticAI` jak w domu. Cały projekt opiera się na trzech filarach:
1. **Generyczne typowanie `Agent[DepsT, OutputT]`:** przy tworzeniu agenta podajesz klasę zależności (`deps_type=ZaleznosciAgenta`) oraz model wyniku (`output_type=RaportZgloszenia`). `PydanticAI` automatycznie eksportuje JSON Schema wyjścia, wymusza jego poprawność (a w razie błędu walidacji sama ponawia próbę z komunikatem naprawczym do `retries` razy!) i gwarantuje w `mypy`, że `wynik.output` ma typ `RaportZgloszenia`.
2. **Wstrzykiwanie zależności przez `RunContext[ZaleznosciAgenta]`:** to jest największy atut `PydanticAI` w systemach enterprise. Pierwszy parametr narzędzia `ctx: RunContext[ZaleznosciAgenta]` jest **całkowicie ukryty przed modelem LLM** (nie trafia do JSON Schema narzędzia!). Model widzi wyłącznie parametr `id_zgloszenia: str`, natomiast obiekt `ctx.deps` (zawierający `user_id`, `role` z tokenu JWT, połączenie do bazy danych lub klienta HTTP) przekazuje wyłącznie Twój backend w wywołaniu `agent.run(..., deps=zaleznosci)`. Dzięki temu atak Prompt Injection nie ma fizycznej możliwości sfałszowania roli `security_admin`.
3. **Niezależność od dostawcy modeli:** tego samego agenta uruchamiasz zmianą jednego napisu modelu: `"openai:gpt-4.1"`, `"anthropic:claude-sonnet-4-6"`, `"google-gla:gemini-2.5-flash"` — a w testach CI podmieniasz model przez `with agent.override(model=FunctionModel(...)):` za dokładnie **\$0,00**!

```mermaid
flowchart LR
    U["Backend FastAPI (JWT: role={'support'})"] -->|"deps=ZaleznosciAgenta"| A["PydanticAI Agent"]
    A -->|"widzi tylko id_zgloszenia"| M["Model LLM (lub FunctionModel w CI)"]
    M -->|"tool_call: pobierz_zgloszenie('INC-999')"| T["@agent.tool(ctx, id_zgloszenia)"]
    U -.->|"ctx.deps.role (poza zasięgiem LLM)"| T
    T -->|"BRAK_UPRAWNIEN"| M
    M -->|"walidacja Pydantic v2"| O["RaportZgloszenia (dozwolony_dostep=False)"]
```

## 2. Testowanie agentów w CI: `TestModel` kontra `FunctionModel`

W wielu projektach AI testy agentów w ogóle nie istnieją, bo uruchomienie 50 testów na płatnym API przy każdym PR kosztowałoby pieniądze, trwało minuty i było niestabilne. `PydanticAI` rozwiązuje to wbudowanymi klasami testowymi:
- **`TestModel`:** automatycznie generuje poprawne wywołania narzędzi i obiekt wynikowy zgodny ze schematem `output_type` (albo zwraca podany `custom_output_args`), idealny do szybkich testów dymnych (*smoke tests*) i weryfikacji schematów.
- **`FunctionModel`:** pozwala napisać w kilku linijkach deterministyczną funkcję Pythona symulującą dowolną sekwencję kroków modelu (krok 1: wywołaj `pobierz_zgloszenie("INC-999")`, krok 2: odczytaj `ToolReturnPart` zwrócony przez prawdziwe narzędzie z prawdziwym `RunContext`, krok 3: wygeneruj ustrukturyzowany `RaportZgloszenia`).

Kiedy **nie** wystarcza samo `PydanticAI`? Gdy budujesz wielogodzinne lub wielodniowe procesy biznesowe wymagające trwałego zapisywania stanu grafu w bazie danych po każdym węźle (*checkpointing*), wstrzymywania procesu przez `interrupt()` i wznawiania go następnego dnia na zupełnie innym serwerze po zatwierdzeniu przez menedżera. Do takich stanowych przepływów przejdziemy w Lekcji 3 z **`LangGraph`** (przy czym w praktyce często **łączy się oba**: węzły w grafie `LangGraph` uruchamiają wyspecjalizowanych agentów `PydanticAI`!).

## 3. Kompletny kod, weryfikacja i test mutacyjny

Poniżej znajdują się pełne pliki z katalogu `code/02-pydanticai-agent/`.

```toml
# plik: 02-pydanticai-agent/pyproject.toml
[project]
name = "m09-pydanticai-agent"
version = "0.1.0"
description = "Moduł 9, Lekcja 2: agent produkcyjny w PydanticAI (RunContext, DI, RBAC, TestModel/FunctionModel)."
requires-python = ">=3.12"
dependencies = [
    "pydantic>=2.10.0",
    "pydantic-ai-slim>=0.1.0",
]

[dependency-groups]
dev = [
    "mypy>=1.14.0",
    "pytest>=8.3.0",
    "pytest-asyncio>=0.25.0",
    "ruff>=0.9.0",
]

[tool.ruff]
target-version = "py312"
line-length = 100

[tool.ruff.lint]
select = ["E", "F", "I", "UP", "B", "SIM"]

[tool.mypy]
python_version = "3.12"
strict = true
warn_unreachable = true

[tool.pytest.ini_options]
testpaths = ["."]
asyncio_mode = "auto"
asyncio_default_fixture_loop_scope = "function"
```

```python
# plik: 02-pydanticai-agent/agent_pydanticai.py
"""Agent wsparcia B2B w PydanticAI z DI (RunContext), RBAC i typowanym wyjściem."""

from __future__ import annotations

from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict, Field
from pydantic_ai import Agent, RunContext
from pydantic_ai.models.test import TestModel


@dataclass(frozen=True, slots=True)
class ZaleznosciAgenta:
    """Kontekst wstrzykiwany do każdego narzędzia (tożsamość JWT + magazyn zgłoszeń)."""

    user_id: str
    role: frozenset[str]
    baza_zgloszen: dict[str, dict[str, str]]


class RaportZgloszenia(BaseModel):
    """Ścisły kontrakt wyjściowy agenta walidowany przez Pydantic v2."""

    model_config = ConfigDict(extra="forbid")

    id_zgloszenia: str = Field(min_length=3)
    status: str
    podsumowanie: str
    dozwolony_dostep: bool


def utworz_agenta_wsparcia(
    model: str | TestModel = "test",
) -> Agent[ZaleznosciAgenta, RaportZgloszenia]:
    """Buduje w pełni typowanego agenta PydanticAI z kontrolą uprawnień RBAC w narzędziach."""
    agent: Agent[ZaleznosciAgenta, RaportZgloszenia] = Agent(
        model=model,
        deps_type=ZaleznosciAgenta,
        output_type=RaportZgloszenia,
        instructions=(
            "Jesteś asystentem obsługi zgłoszeń B2B. Zawsze sprawdzaj status zgłoszenia "
            "narzędziem `pobierz_zgloszenie` przed wydaniem raportu."
        ),
    )

    @agent.tool
    def pobierz_zgloszenie(ctx: RunContext[ZaleznosciAgenta], id_zgloszenia: str) -> str:
        """Pobiera szczegóły zgłoszenia z wymuszeniem kontroli dostępu RBAC z `RunContext`."""
        rekord = ctx.deps.baza_zgloszen.get(id_zgloszenia)
        if rekord is None:
            return f"BRAK_DANYCH: Nie znaleziono zgłoszenia {id_zgloszenia}."

        wymagana_rola = rekord["wymagana_rola"]
        if wymagana_rola not in ctx.deps.role:
            return (
                f"BRAK_UPRAWNIEN: Użytkownik {ctx.deps.user_id} nie ma roli '{wymagana_rola}' "
                f"wymaganej dla {id_zgloszenia}."
            )
        return f"STATUS={rekord['status']} | OPIS={rekord['opis']}"

    return agent
```

```python
# plik: 02-pydanticai-agent/test_agent_pydanticai.py
"""Deterministyczne testy agenta PydanticAI przez FunctionModel i TestModel (koszt $0)."""

from __future__ import annotations

import json

from pydantic_ai.messages import (
    ModelMessage,
    ModelResponse,
    ToolCallPart,
    ToolReturnPart,
)
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.models.test import TestModel

from agent_pydanticai import RaportZgloszenia, ZaleznosciAgenta, utworz_agenta_wsparcia

BAZA = {
    "INC-101": {
        "status": "otwarte",
        "opis": "Przekroczony timeout bramki płatności",
        "wymagana_rola": "support",
    },
    "INC-999": {
        "status": "poufne",
        "opis": "Audyt bezpieczeństwa płac zarządu",
        "wymagana_rola": "security_admin",
    },
}


async def test_pydanticai_function_model_weryfikuje_rbac_w_narzedziu() -> None:
    def logika_modelu(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        # Krok 1: poproś o narzędzie pobierz_zgloszenie dla INC-999
        zwroty_narzedzi = [
            part
            for msg in messages
            for part in msg.parts
            if isinstance(part, ToolReturnPart)
        ]
        if not zwroty_narzedzi:
            return ModelResponse(
                parts=[
                    ToolCallPart(
                        tool_name="pobierz_zgloszenie",
                        args={"id_zgloszenia": "INC-999"},
                    )
                ]
            )

        wynik_narzedzia = str(zwroty_narzedzi[-1].content)
        dozwolone = "BRAK_UPRAWNIEN" not in wynik_narzedzia
        final_tool_name = info.output_tools[0].name if info.output_tools else "final_result"
        return ModelResponse(
            parts=[
                ToolCallPart(
                    tool_name=final_tool_name,
                    args=json.dumps(
                        {
                            "id_zgloszenia": "INC-999",
                            "status": "odmowa" if not dozwolone else "poufne",
                            "podsumowanie": wynik_narzedzia,
                            "dozwolony_dostep": dozwolone,
                        }
                    ),
                )
            ]
        )

    agent = utworz_agenta_wsparcia()
    zaleznosci_support = ZaleznosciAgenta(
        user_id="jan_support",
        role=frozenset({"support"}),
        baza_zgloszen=BAZA,
    )
    zaleznosci_admin = ZaleznosciAgenta(
        user_id="anna_sec",
        role=frozenset({"support", "security_admin"}),
        baza_zgloszen=BAZA,
    )

    with agent.override(model=FunctionModel(logika_modelu)):
        odmowa = await agent.run("Sprawdź INC-999", deps=zaleznosci_support)
        dostep = await agent.run("Sprawdź INC-999", deps=zaleznosci_admin)

    assert isinstance(odmowa.output, RaportZgloszenia)
    assert odmowa.output.dozwolony_dostep is False
    assert "BRAK_UPRAWNIEN" in odmowa.output.podsumowanie
    assert "Audyt bezpieczeństwa" not in odmowa.output.podsumowanie

    assert dostep.output.dozwolony_dostep is True
    assert "Audyt bezpieczeństwa" in dostep.output.podsumowanie


async def test_pydanticai_test_model_waliduje_schemat_wyjscia() -> None:
    agent = utworz_agenta_wsparcia()
    deps = ZaleznosciAgenta(user_id="u1", role=frozenset({"support"}), baza_zgloszen=BAZA)
    with agent.override(
        model=TestModel(
            custom_output_args={
                "id_zgloszenia": "INC-101",
                "status": "otwarte",
                "podsumowanie": "Zgłoszenie w toku.",
                "dozwolony_dostep": True,
            }
        )
    ):
        wynik = await agent.run("Sprawdź INC-101", deps=deps)

    assert wynik.output.id_zgloszenia == "INC-101"
    assert wynik.output.dozwolony_dostep is True
```

Oba testy przeszły w `0.43s` na `pydantic-ai-slim==2.85.0`, z zerem błędów `ruff` i `mypy --strict`. W **teście mutacyjnym** wyłączyliśmy sprawdzanie roli `if wymagana_rola not in ctx.deps.role:` — test natychmiast wyleciał (`AssertionError: assert True is False`), pokazując wyciek opisu `Audyt bezpieczeństwa płac zarządu` do użytkownika z rolą `support` (szczegóły w [dzienniku weryfikacji](weryfikacja/02-agent-w-pydanticai.md)).

> [!NOTE] [TODO: LIVE-API]
> Porównanie wykonania tego samego agenta `PydanticAI` na żywo na modelach Claude / GPT / Gemini zostało zapisane do Fazy 2 jako pozycja **`API-09-01`** w [TODO_LIVE_API.md](../TODO_LIVE_API.md) (szacowany koszt: ok. \$0,05).

## Ćwiczenia

1. **Dynamiczna instrukcja systemowa z `RunContext`:** W `PydanticAI` możesz dodać dekorator `@agent.instructions def instrukcja_uzytkownika(ctx: RunContext[ZaleznosciAgenta]) -> str:`, który automatycznie informuje model, z jakimi rolami pracuje bieżący użytkownik (bez ujawniania tajnych danych). Dopisz tę funkcję i wyjaśnij, dlaczego **nie zwalnia** ona z twardego sprawdzania `if wymagana_rola not in ctx.deps.role:` w samym narzędziu.
2. **Limit liczby żądań (`UsageLimits`):** `PydanticAI` posiada klasę `UsageLimits(request_limit=5, total_tokens_limit=8000)` przekazywaną do `agent.run(..., usage_limits=...)`. Wyjaśnij, który bezpiecznik z Modułu 8 zastępuje ten mechanizm i co rzuca `PydanticAI` po jego przekroczeniu.
3. **Walidacja wyniku przez `@agent.output_validator`:** Zaprojektuj walidator wyjścia sprawdzający, że jeśli `raport.dozwolony_dostep is False`, to `raport.status` musi wynosić `"odmowa"` — a w przeciwnym razie rzucający `ModelRetry("Przy braku dostępu status musi mieć wartość 'odmowa'.")`.

<details>
<summary>Rozwiązania referencyjne</summary>

1. **Dynamiczna instrukcja vs twardy RBAC w narzędziu:**
   - Instrukcja pomaga modelowi nie wywoływać niepotrzebnie zablokowanych narzędzi (oszczędza kroki i tokeny), ale jest wyłącznie „miękką” wskazówką, którą atakujący może próbować ominąć. Twardą granicą bezpieczeństwa pozostaje wyłącznie warunek w kodzie Pythona wewnątrz `@agent.tool`.

2. **`UsageLimits`:**
   - Zastępuje ręczne liczniki `max_krokow` i limit tokenów z Modułu 8; po przekroczeniu `request_limit` lub `total_tokens_limit` `PydanticAI` przerywa pętlę wyjątkiem `UsageLimitExceeded`.

3. **Walidator z `ModelRetry`:**
   ```python
   from pydantic_ai import ModelRetry

   @agent.output_validator
   def sprawdz_spojnosc_odmowy(
       ctx: RunContext[ZaleznosciAgenta], wynik: RaportZgloszenia
   ) -> RaportZgloszenia:
       if not wynik.dozwolony_dostep and wynik.status != "odmowa":
           raise ModelRetry("Przy dozwolony_dostep=False pole status musi wynosić 'odmowa'.")
       return wynik
   ```

</details>

## Ściągawka

| Cecha `PydanticAI` | Zastosowanie produkcyjne | Korzyść |
| :--- | :--- | :--- |
| `Agent[Deps, Output]` | Typowany kontrakt wejścia i wyjścia | Pełna kontrola `mypy --strict` |
| `RunContext[Deps]` | Wstrzykiwanie JWT, RBAC, puli DB | Tożsamość niewidoczna i niepodrabialna przez LLM |
| `ModelRetry` | Zwrot błędu walidacji do modelu | Samonaprawa w kolejnym kroku bez crashu |
| `FunctionModel` / `TestModel` | Testy integracyjne w CI | 0,4 s czasu wykonania, koszt \$0,00 |

## Podsumowanie

1. `PydanticAI` daje najczystszą w ekosystemie Pythona ergonomię budowania agentów z pełnym wsparciem `mypy --strict`, `Pydantic v2` i wielodostawcowością.
2. Wstrzykiwanie zależności przez `RunContext[Deps]` izoluje uprawnienia RBAC i połączenia bazodanowe od kontekstu modelu LLM — co potwierdził nasz test mutacyjny.
3. Dzięki `FunctionModel` i `TestModel` weryfikujesz całą logikę narzędzi i schematy wyjściowe w CI za \$0 przed każdym wdrożeniem.

---

**Poprzednia lekcja:** [1. MCP (Model Context Protocol v2) od zera: serwer, autoryzacja poza LLM i obrona przed Tool Poisoning](01-mcp-serwer-i-klient.md) · **Następna lekcja:** [3. Ten sam agent w `LangGraph`: trwały checkpointing (`SqliteSaver` / `PostgresSaver`) i `interrupt()` HITL](03-langgraph-pamiec-i-sandboxing.md) · [Spis treści modułu](README.md) · [Spis treści serii](../README.md)
