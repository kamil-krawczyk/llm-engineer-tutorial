---
id: llm-eng-10-02
title: Orkiestracja wieloagentowa (subagenci, izolacja kontekstu) i protokół A2A
difficulty: Zaawansowany
section: Część IV — Agenci, Tool Use, MCP i Harness Engineering
prerequisites:
  - 01-harness-engineering-i-kompakcja-kontekstu.md
---

# 2. Orkiestracja wieloagentowa (subagenci, izolacja kontekstu, budżet) i protokół A2A

## Informacje o module

- **Poziom trudności:** Zaawansowany.
- **Wymagania wstępne:** [Lekcja 1: Harness Engineering](01-harness-engineering-i-kompakcja-kontekstu.md) oraz [Moduł 2: `asyncio`](../02-python-async-fastapi-dane/01-gil-asyncio-i-httpx-respx.md).
- **Cele nauki:** Po tej lekcji potrafisz:
  1. Ocenić, kiedy system wieloagentowy (*supervisor / subagents / handoffs*) daje realny zysk (**izolacja kontekstu**, równoległość, separacja uprawnień), a kiedy jest szkodliwym przerostem formy.
  2. Zbudować asynchroniczny orkiestrator subagentów (`OrkiestratorSubagentow`) propagujący `trace_id`, pilnujący wspólnego budżetu USD i izolujący wewnętrzne tokeny narzędzi.
  3. Rozróżnić protokół **MCP** (agent ↔ narzędzia/dane) od protokołu **A2A** (*Agent-to-Agent*, `/.well-known/agent.json`) i zwalidować kontrakt *Agent Card*.

---

Jedną z największych pułapek początkujących (i wielu pokazowych frameworków z mediów społecznościowych) jest tworzenie „zespołu 5 agentów” — Menadżera, Analityka, Programisty, Recenzenta i Redaktora — do prostego zadania, które **jeden dobrze zaprojektowany agent z 3 narzędziami** rozwiąże 4× taniej, 3× szybciej i z mniejszą liczbą błędów. Każde przekazanie tekstu między agentami działa bowiem jak zabawa w „głuchy telefon”: rośnie skumulowane ryzyko błędu (jeśli każdy z 4 etapów ma 90% skuteczności, całość ma już tylko `0,9^4 = 65,6%`), rośnie latencja i mnoży się koszt tokenów.

W produkcji systemy wieloagentowe budujemy więc **nie dla efektownego diagramu ról**, lecz wyłącznie wtedy, gdy rozwiązują konkretny problem inżynierski, z którym pojedynczy agent sobie nie radzi.

## 1. Kiedy subagenci naprawdę pomagają, a kiedy szkodzą

System z orkiestratorem (*supervisor*) i wyspecjalizowanymi subagentami daje mierzalną przewagę w dokładnie trzech sytuacjach:

1. **Izolacja kontekstu (*Context Isolation*):** to najważniejszy, a często niedoceniany zysk. Wyobraź sobie, że raport kwartalny wymaga przejrzenia 15 dokumentów PDF w RAG (8 000 tokenów śladów pośrednich) oraz uruchomienia 4 zapytań SQL z diagnostyką błędów (6 000 tokenów pośrednich). Jeśli zrobi to jeden agent w jednej historii, główne okno puchnie o 14 000 tokenów jednorazowego szumu. Gdy delegujesz te zadania do dwóch efemerycznych subagentów (`research_rag` i `sql_analityk`), każdy z nich zużywa swoje tokeny w **izolowanym oknie, które znika po zakończeniu podzadania**, a do orkiestratora wraca wyłącznie zwięzły, zwalidowany obiekt `WynikSubagenta` (~30 tokenów). Główne okno pozostaje czyste!
2. **Równoległość (`asyncio.gather`):** gdy podzadania są od siebie niezależne (np. równoczesne sprawdzenie umowy SLA w bazie wektorowej, statystyk incydentów w Postgresie oraz logów błędów), wykonanie ich równolegle w `asyncio` skraca czas oczekiwania użytkownika (*wall-clock latency*) z `T1 + T2 + T3` do `max(T1, T2, T3)` — typowo o **50–70%**.
3. **Separacja uprawnień (*Least Privilege*) i dobór modeli:** subagent przeglądający niezaufane strony internetowe lub załączniki e-mail otrzymuje wyłącznie narzędzia `READ_ONLY` i tani, szybki model (np. `gpt-4o-mini` / `Claude Haiku` / `Gemini Flash`), dzięki czemu nawet w razie *Indirect Prompt Injection* fizycznie nie ma dostępu do narzędzi zapisujących. Dopiero zsyntetyzowany wynik trafia do głównego agenta (albo bramki HITL), który operuje na wyższych uprawnieniach.

### Supervisor (subagenci jako narzędzia) kontra Handoffs (przekazanie pałeczki)

W praktyce produkcyjnej spotkasz dwie główne topologie wieloagentowe:
- **Supervisor / Orchestrator-Workers (wzorzec z tej lekcji):** jeden centralny orkiestrator planuje podzadania, wywołuje subagentów (często równolegle) i zawsze sam wykonuje końcową syntezę. Najłatwiejszy do debugowania, kontrolowania budżetu USD i testowania w Evals (Moduł 11).
- **Handoffs / Swarm (przekazanie sesji):** np. w call-center agent „Recepcja” po rozpoznaniu intencji oddaje pełną kontrolę nad rozmową z klientem wyspecjalizowanemu agentowi „Reklamacje” albo „Wsparcie Techniczne”, podmieniając zestaw dostępnych narzędzi i prompt systemowy w trakcie tej samej sesji. Działa świetnie w dialogach wieloturowych, ale wymaga twardego limitu liczby przekazań (np. `max_handoffs = 3`), aby uniknąć nieskończonego odbijania użytkownika między dwoma agentami (*ping-pong loop*).

```mermaid
flowchart TD
    O["Orkiestrator (wspólny trace_id + max_budzet_usd)"] -->|"asyncio.gather"| A1["Subagent: research_rag (izolowane okno 8k tok)"]
    O -->|"asyncio.gather"| A2["Subagent: sql_analityk (izolowane okno 6k tok)"]
    A1 -->|"WynikSubagenta (30 tok)"| S["Synteza w czystym kontekście"]
    A2 -->|"WynikSubagenta (30 tok)"| S
```

## 2. Kontrola kosztów, propagacja `trace_id` i pułapki rojów (*Multi-Agent Failure Modes*)

Gdy uruchamiasz wielu agentów równolegle, dwa pozornie proste detale operacyjne decydują o tym, czy system przetrwa pierwszą awarię na produkcji:
- **Wspólny budżet i podział limitu:** bez twardego limitu na poziomie orkiestratora (`max_budzet_usd`) jeden subagent wpadający w pętlę ponowień może w minutę wydać kilkadziesiąt dolarów. W naszym orkiestratorze budżet jest dzielony na podzadania (`budzet_na_agenta`) już w kontrakcie `ZadanieSubagenta`, a po zebraniu wyników dodatkowo sprawdzamy sumę rzeczywistych kosztów (`BladBudzetuRoju`).
- **Propagacja `trace_id` (Distributed Tracing):** jeśli nie przekażesz jednego identyfikatora `trace_id` z orkiestratora do każdego `ZadanieSubagenta` i z powrotem w `WynikSubagenta`, to w Langfuse / OpenTelemetry (Moduł 11) zobaczysz 5 oderwanych, niepowiązanych wywołań LLM zamiast jednego drzewa wywołań (*parent span → child spans*) i nie policzysz rzeczywistego kosztu ani latencji pojedynczego żądania użytkownika.
- **Unikanie „rozmów towarzyskich” między agentami:** nigdy nie łącz subagentów otwartym czatem bez twardego schematu `Pydantic` (`ZadanieSubagenta` → `WynikSubagenta`). Luźne wiadomości tekstowe powodują puchnięcie promptów i utratę determinizmu.

## 3. Protokół A2A (*Agent-to-Agent*) kontra MCP

W architekturach korporacyjnych 2026 roku pojawiają się obok siebie dwa otwarte standardy, które **nie konkurują ze sobą, lecz rozwiązują dwie różne płaszczyzny integracji**:

- **MCP (*Model Context Protocol*, Moduł 9):** integracja **wertykalna** — łączy Twojego agenta z jego **narzędziami i zasobami** wewnątrz własnej domeny (baza SQL, Jira, repozytorium Git, system plików). Agent widzi konkretne schematy funkcji i sam decyduje, jakie argumenty przekazać do narzędzia.
- **A2A (*Agent-to-Agent*):** integracja **horyzontalna** — łączy **niezależnych, autonomicznych agentów należących do różnych zespołów, działów lub wręcz różnych firm** (np. Twój agent zakupowy zlecający zadanie agentowi rozliczeniowemu partnera albo agentowi spedycyjnemu). Partner nie chce udostępniać Ci swojej wewnętrznej bazy danych ani serwerów MCP — udostępnia natomiast wysokopoziomowego agenta realizującego konkretne zadania (*Tasks*) z asynchronicznym statusem (`submitted` → `working` → `input-required` → `completed`).

Punktem wejścia w protokole A2A jest ustandaryzowana wizytówka **`Agent Card`** publikowana pod adresem **`/.well-known/agent.json`**. Zawiera ona nazwę agenta, adres HTTPS, wersję semantyczną (`1.2.0`), listę obsługiwanych umiejętności (*skills*, np. `audit_invoice`, `verify_vat`) oraz wymagane schematy uwierzytelniania (np. `oauth2`, mTLS). Co kluczowe z perspektywy bezpieczeństwa: **`Agent Card` opisuje kontrakt zewnętrzny, nie ujawniając wewnętrznych promptów, modeli ani narzędzi MCP partnera** — a nasz model `AgentCardA2A` z `extra="forbid"` twardo waliduje taką wizytówkę przed wysłaniem jakiegokolwiek zlecenia.

## 4. Kompletny kod — omówienie i weryfikacja

Poniższy pakiet `02-multi-agent-a2a` implementuje w pełni typowany (`mypy --strict`) szkielet produkcyjny:
- **`AgentCardA2A`** — ścisła walidacja `Pydantic v2` dla wizytówki A2A (wymuszony prefiks `http(s)://`, wersja SemVer `X.Y.Z`, co najmniej 1 umiejętność, brak nieznanych pól `extra="forbid"`).
- **`ZadanieSubagenta` i `WynikSubagenta`** — niezmienne (`frozen=True`) kontrakty wejścia i wyjścia izolujące kontekst subagenta od głównego orkiestratora.
- **`Subagent(Protocol)`** — czyste wstrzykiwanie zależności (DI), dzięki któremu w testach używamy deterministycznego `StubSubagent`, a w produkcji możemy podpiąć zarówno lokalnego agenta `PydanticAI`, jak i zdalnego klienta A2A po HTTP!
- **`OrkiestratorSubagentow`** — równoległe wykonanie przez `asyncio.gather`, egzekucja wspólnego limitu `max_budzet_usd`, propagacja `trace_id` oraz pomiar `tokeny_zaoszczedzone_przez_izolacje`.

```toml
# plik: 02-multi-agent-a2a/pyproject.toml
[project]
name = "m10-multi-agent-a2a"
version = "0.1.0"
description = "Moduł 10, Lekcja 2: Orkiestracja wieloagentowa (subagenci z izolacją kontekstu, budżet, trace_id) i A2A Agent Card."
requires-python = ">=3.12"
dependencies = [
    "pydantic>=2.10.0",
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
# plik: 02-multi-agent-a2a/multi_agent_a2a.py
"""Orkiestrator wieloagentowy (izolacja kontekstu, budżet, trace_id) i kontrakt A2A Agent Card."""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field


class AgentCardA2A(BaseModel):
    """Minimalny kontrakt wizytówki A2A (`/.well-known/agent.json`) do odkrywania agentów."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=2)
    url: str = Field(pattern=r"^https?://")
    version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    skills: list[str] = Field(min_length=1)
    auth_schemes: list[str] = Field(default_factory=lambda: ["oauth2"])


class ZadanieSubagenta(BaseModel):
    """Wąski, izolowany kontrakt przekazywany subagentowi (bez pełnej historii rozmowy)."""

    model_config = ConfigDict(frozen=True)

    trace_id: str
    cel: str
    limit_kosztu_usd: float = Field(gt=0.0)


class WynikSubagenta(BaseModel):
    """Zwięzły artefakt zwracany orkiestratorowi (ślad narzędzi zostaje w subagencie)."""

    model_config = ConfigDict(frozen=True)

    agent: str
    trace_id: str
    podsumowanie: str
    koszt_usd: float = Field(ge=0.0)
    zuzyte_tokeny_wewnetrzne: int = Field(ge=0)


class Subagent(Protocol):
    nazwa: str

    async def wykonaj(self, zadanie: ZadanieSubagenta) -> WynikSubagenta: ...


@dataclass(slots=True)
class RaportOrkiestratora:
    trace_id: str
    synteza: str
    laczny_koszt_usd: float
    tokeny_zaoszczedzone_przez_izolacje: int
    wyniki_subagentow: list[WynikSubagenta] = field(default_factory=list)


class BladBudzetuRoju(RuntimeError):
    """Podnoszony, gdy łączny koszt podzadań przekracza budżet główny orkiestratora."""


class OrkiestratorSubagentow:
    """Równolegle uruchamia wyspecjalizowanych subagentów z twardym budżetem i wspólnym trace_id."""

    def __init__(self, subagenci: Sequence[Subagent], *, max_budzet_usd: float = 0.50) -> None:
        if not subagenci:
            raise ValueError("Orkiestrator wymaga co najmniej jednego subagenta.")
        self._subagenci = list(subagenci)
        self._max_budzet_usd = max_budzet_usd

    async def wykonaj_rownolegle(self, trace_id: str, cel_glowny: str) -> RaportOrkiestratora:
        budzet_na_agenta = round(self._max_budzet_usd / len(self._subagenci), 6)
        zadania = [
            agent.wykonaj(
                ZadanieSubagenta(
                    trace_id=trace_id,
                    cel=f"{cel_glowny} [obszar: {agent.nazwa}]",
                    limit_kosztu_usd=budzet_na_agenta,
                )
            )
            for agent in self._subagenci
        ]
        wyniki = await asyncio.gather(*zadania)

        laczny_koszt = round(sum(w.koszt_usd for w in wyniki), 6)
        if laczny_koszt > self._max_budzet_usd:
            raise BladBudzetuRoju(
                f"Przekroczono budżet orkiestratora: ${laczny_koszt:.4f} > "
                f"${self._max_budzet_usd:.4f}."
            )

        # Izolacja kontekstu: do głównego promptu trafiają tylko krótkie podsumowania
        tokeny_wew = sum(w.zuzyte_tokeny_wewnetrzne for w in wyniki)
        tokeny_podsumowan = sum(max(1, len(w.podsumowanie) // 4) for w in wyniki)
        zaoszczedzone = max(0, tokeny_wew - tokeny_podsumowan)

        synteza = " | ".join(f"[{w.agent}] {w.podsumowanie}" for w in wyniki)
        return RaportOrkiestratora(
            trace_id=trace_id,
            synteza=synteza,
            laczny_koszt_usd=laczny_koszt,
            tokeny_zaoszczedzone_przez_izolacje=zaoszczedzone,
            wyniki_subagentow=list(wyniki),
        )
```

```python
# plik: 02-multi-agent-a2a/test_multi_agent_a2a.py
"""Testy równoległego orkiestratora subagentów, budżetu kosztów, trace_id i A2A Agent Card."""

from __future__ import annotations

import asyncio

import pytest
from pydantic import ValidationError

from multi_agent_a2a import (
    AgentCardA2A,
    BladBudzetuRoju,
    OrkiestratorSubagentow,
    WynikSubagenta,
    ZadanieSubagenta,
)


class StubSubagent:
    def __init__(self, nazwa: str, podsumowanie: str, koszt_usd: float, tokeny_wew: int) -> None:
        self.nazwa = nazwa
        self._podsumowanie = podsumowanie
        self._koszt = koszt_usd
        self._tokeny_wew = tokeny_wew

    async def wykonaj(self, zadanie: ZadanieSubagenta) -> WynikSubagenta:
        await asyncio.sleep(0.01)
        return WynikSubagenta(
            agent=self.nazwa,
            trace_id=zadanie.trace_id,
            podsumowanie=self._podsumowanie,
            koszt_usd=self._koszt,
            zuzyte_tokeny_wewnetrzne=self._tokeny_wew,
        )


async def test_orkiestrator_propaguje_trace_id_i_izoluje_kontekst_subagentow() -> None:
    subagenci = [
        StubSubagent("research_rag", "SLA P0 = 15 min.", 0.04, tokeny_wew=8_000),
        StubSubagent("sql_analityk", "3 incydenty P0 w Q3.", 0.03, tokeny_wew=6_000),
    ]
    ork = OrkiestratorSubagentow(subagenci, max_budzet_usd=0.20)
    raport = await ork.wykonaj_rownolegle("trace-abc-123", "Raport SLA za Q3")

    assert raport.trace_id == "trace-abc-123"
    assert all(w.trace_id == "trace-abc-123" for w in raport.wyniki_subagentow)
    assert raport.laczny_koszt_usd == pytest.approx(0.07)
    assert raport.tokeny_zaoszczedzone_przez_izolacje > 13_000
    assert "[research_rag]" in raport.synteza
    assert "[sql_analityk]" in raport.synteza


async def test_orkiestrator_blokuje_przekroczenie_budzetu() -> None:
    subagenci = [
        StubSubagent("a1", "OK", 0.30, tokeny_wew=2_000),
        StubSubagent("a2", "OK", 0.30, tokeny_wew=2_000),
    ]
    ork = OrkiestratorSubagentow(subagenci, max_budzet_usd=0.50)
    with pytest.raises(BladBudzetuRoju, match="Przekroczono budżet"):
        await ork.wykonaj_rownolegle("trace-over", "Zbyt drogie zadanie")


def test_agent_card_a2a_waliduje_kontrakt_odkrywania() -> None:
    karta = AgentCardA2A(
        name="billing-compliance-agent",
        url="https://agents.firma.pl/billing",
        version="1.2.0",
        skills=["audit_invoice", "verify_vat"],
    )
    assert karta.auth_schemes == ["oauth2"]

    with pytest.raises(ValidationError):
        AgentCardA2A(
            name="x",
            url="ftp://niepoprawny",
            version="v1",
            skills=[],
        )
```

### Co potwierdzają trzy testy akceptacyjne

- `test_orkiestrator_propaguje_trace_id_i_izoluje_kontekst_subagentow` sprawdza spójność `trace_id` we wszystkich podzadaniach, sumowanie kosztów (`\$0.04 + \$0.03 = \$0.07`) oraz konkretny zysk z izolacji kontekstu: z 14 000 tokenów wewnętrznych subagentów do głównego okna syntezy trafiły zaledwie krótkie podsumowania, oszczędzając ponad 13 000 tokenów!
- `test_orkiestrator_blokuje_przekroczenie_budzetu` potwierdza, że przekroczenie wspólnego budżetu (`\$0.60 > \$0.50`) deterministycznie podnosi `BladBudzetuRoju` zamiast cicho generować nieograniczone koszty.
- `test_agent_card_a2a_waliduje_kontrakt_odkrywania` dowodzi, że zniekształcona wizytówka partnera (`ftp://`, błędna wersja `v1`, pusta lista umiejętności) zostaje odrzucona przez `Pydantic` przed nawiązaniem jakiegokolwiek połączenia.

Szczegóły weryfikacji w [dzienniku weryfikacji](weryfikacja/02-multi-agent-subagenci-i-protokol-a2a.md).

## Ćwiczenia

1. **Graceful degradation przy awarii jednego subagenta:** W `wykonaj_rownolegle` użyliśmy `asyncio.gather(*zadania)`. Co się stanie, gdy jeden z dwóch subagentów rzuci wyjątek timeoutu? Zaproponuj użycie `return_exceptions=True` oraz zwrócenie częściowego raportu z jawną listą nieudanych podzadań.
2. **MCP vs A2A w firmie B2B:** Masz wewnętrznego agenta wsparcia, który musi: (a) odpytywać bazę Postgres i Jirę, oraz (b) zlecać zewnętrznemu agentowi firmy kurierskiej śledzenie przesyłki bez dostępu do jej bazy danych. Który protokół wybierzesz do (a), a który do (b) i dlaczego?
3. **Ochrona przed nieskończoną pętlą w architekturze *Handoffs*:** Zaprojektuj w prostym schemacie regułę bezpieczeństwa, która zapobiega wzajemnemu przerzucaniu tej samej sprawy między agentem „Billing” a „Support” (*ping-pong loop*) oraz ogranicza głębokość rekurencji subagentów.

<details>
<summary>Rozwiązania referencyjne</summary>

1. **Odporność na częściową awarię:**
   - Domyślnie `asyncio.gather(*zadania)` przerywa całe żądanie, gdy padnie choć jeden subagent (użytkownik dostaje HTTP 500 mimo gotowego wyniku z drugiego źródła).
   - Przekazanie `return_exceptions=True` (w połączeniu z `asyncio.wait_for(..., timeout=15.0)` per subagent) pozwala odfiltrować poprawne obiekty `WynikSubagenta` od wyjątków `BaseException`, zalogować awarię pod wspólnym `trace_id` i zwrócić częściową syntezę z jawnym zastrzeżeniem (*„Brak danych z modułu SQL z powodu timeoutu”*).
2. **Dobór MCP vs A2A:**
   - Do (a) (Postgres i Jira wewnątrz Twojej firmy) używasz **MCP** — masz bezpośredni, deterministyczny dostęp do narzędzi i schematów zasobów.
   - Do (b) (autonomiczny agent firmy kurierskiej poza Twoją granicą zaufania) używasz **A2A** — odkrywasz umiejętności przez `/.well-known/agent.json`, uwierzytelniasz się przez OAuth 2.0 i zlecasz wysokopoziomowe zadanie bez wglądu w prywatną infrastrukturę partnera.
3. **Ograniczenie pętli *handoffs* i rekurencji:**
   - W kontekście zlecenia propagujesz dwa niezmienne liczniki: `glebokosc_delegacji` (z limitem np. `max_depth = 2`, blokującym wywoływanie subagentów przez subagentów w nieskończoność) oraz historię odwiedzonych agentów `odwiedzeni_agenci: tuple[str, ...]` (z twardym limitem `max_handoffs = 3` i zakazem powrotu do agenta, który właśnie przekazał sprawę — w razie wykrycia cyklu sprawa trafia do człowieka w kolejce HITL).

</details>

## Ściągawka

| Wymiar | MCP | A2A (*Agent-to-Agent*) |
| :--- | :--- | :--- |
| Relacja | Agent ↔ narzędzia i dane (wertykalna) | Agent ↔ agent (horyzontalna, między domenami/firmami) |
| Odkrywanie możliwości | `tools/list`, `resources/list` | `Agent Card` (`/.well-known/agent.json`) |
| Granica prywatności | Narzędzia należą do domeny hosta/organizacji | Wewnętrzne prompty, modele i narzędzia partnera pozostają ukryte |
| Typowy czas wykonania | Krótkie wywołanie RPC (milisekundy–sekundy) | Także długie, asynchroniczne zadania (*Tasks* z pollingiem/SSE) |

## Podsumowanie

1. Architektura wieloagentowa broni się wyłącznie przez **izolację kontekstu**, **równoległość (`asyncio.gather`)** i **separację uprawnień** — nigdy jako sztuczny teatr ról dla prostego zadania.
2. Każdy orkiestrator produkcyjny wymaga twardych typowanych kontraktów (`ZadanieSubagenta` / `WynikSubagenta`), wspólnego limitu budżetu USD oraz propagacji `trace_id` przez wszystkie podzadania.
3. **MCP** i **A2A** tworzą spójną parę standardów: MCP łączy agenta z jego narzędziami, a A2A (`Agent Card`) pozwala autonomicznym agentom współpracować bezpiecznie między zespołami i organizacjami.

---

**Poprzednia lekcja:** [1. Harness Engineering i Context Engineering dla pętli agentowych](01-harness-engineering-i-kompakcja-kontekstu.md) · **Następna lekcja:** [3. Pamięć warstwowa, Durable Execution i realny Sandboxing kontenerowy](03-pamiec-warstwowa-durable-execution-i-sandboxing.md) · [Spis treści modułu](README.md) · [Spis treści serii](../README.md)
