---
id: 09-01-tracing-opentelemetry-langfuse-i-error-analysis
title: Tracing OpenTelemetry, Langfuse i Error Analysis
difficulty: średniozaawansowany
section: Część V — Evals, Obserwowalność i Bezpieczeństwo
prerequisites:
  - 09-mcp-pydanticai-langgraph/03-langgraph-pamiec-i-sandboxing.md
---

# 1. Tracing OpenTelemetry, Langfuse i Error Analysis

## Informacje o module

- **Poziom trudności:** średniozaawansowany.
- **Wymagania wstępne:** ukończony [Moduł 9: MCP, PydanticAI i LangGraph](../09-mcp-pydanticai-langgraph/README.md). Nie musisz znać wcześniej OpenTelemetry ani mieć uruchomionego serwera Langfuse — całą mechanikę drzewa spanów przetestujesz lokalnie w pamięci bez żadnego konta chmurowego.
- **Cele nauki:** po tej lekcji będziesz potrafić:
  1. Zaprojektować hierarchiczne drzewo spanów OpenTelemetry (z konwencjami semantycznymi `gen_ai.*`) obejmujące wyszukiwanie RAG, wywołania narzędzi i generację LLM.
  2. Rozdzielić warstwę instrumentacji (OTel SDK) od warstwy przechowywania i wizualizacji (self-hosted **Langfuse** przez OTLP), nie wiążąc kodu biznesowego z jednym dostawcą SaaS.
  3. Przeprowadzić systematyczną analizę błędów (*Error Analysis*), zbudować *Golden Dataset* (50–100 przypadków) i policzyć taksonomię trybów awarii, aby naprawiać największy problem zamiast zgadywać.

W klasycznym backendzie w Go albo Dart awaria aplikacji ma zazwyczaj jednoznaczny ślad: kod HTTP `500`, `panic` albo wyjątek ze stosem wywołań. W systemie LLM aplikacja bardzo często zwraca poprawny kod HTTP `200 OK`, poprawny JSON i płynne polskie zdanie — a mimo to odpowiedź jest całkowicie bezużyteczna albo szkodliwa biznesowo, bo retriever zwrócił przestarzały załącznik, reranker uciął właściwy akapit, albo model zignorował instrukcję z promptu systemowego. Co gorsza, zmiana jednego zdania w prompcie potrafi naprawić pięć zgłoszeń i po cichu zepsuć dziesięć innych.

Z tego powodu w inżynierii LLM nie da się rozwijać systemu „na oko” w oknie czatu. Potrzebujesz dwóch filarów: **obserwowalności rozproszonej** (*distributed tracing*), która zapisuje dokładną ścieżkę każdego zapytania wraz z tokenami, kosztami i wersją promptu, oraz **Error Analysis** — dyscypliny ręcznego czytania śladów (*traces*) i grupowania porażek w mierzalne kategorie przed napisaniem pierwszej linijki poprawki. W tej lekcji zbudujesz najpierw rdzeń śledzenia w standardzie OpenTelemetry z testami w pamięci, zobaczysz jak podpiąć go bez zmiany logiki biznesowej do self-hosted Langfuse z naszego `docker-compose.yml`, a na końcu wdrożysz proces budowy zbioru referencyjnego (*Golden Dataset*).

## 1. Dlaczego zwykłe logi nie wystarczają w systemach LLM

Kiedy pojedyncze zapytanie użytkownika trafia do produkcyjnego kopilota, pod spodem dzieje się cały ciąg kroków o różnym czasie trwania i różnym koszcie: zapytanie przechodzi przez filtr bezpieczeństwa, potem trafia do wyszukiwarki hybrydowej (BM25 i Qdrant), następnie do rerankera, potem do modelu LLM (który może wywołać dwa narzędzia MCP), a na końcu do walidatora cytowań. Jeśli w każdym z tych miejsc wypiszesz zwykłą linię `logger.info(...)`, dostaniesz płaski strumień tekstu wymieszany z tysiącem innych równoległych żądań w `asyncio`. Z płaskiego logu nie odtworzysz łatwo ani tego, który dokładnie krok zajął 3,4 sekundy z 4,1 sekundy całkowitego czasu, ani ile kosztowała cała pętla agentowa dla jednego `session_id`.

Rozwiązaniem znanym z inżynierii systemów rozproszonych jest **ślad** (ang. *trace*) składający się z drzewa **spanów** (ang. *spans*). Każdy span ma unikalny identyfikator `span_id`, wspólny dla całego żądania `trace_id`, wskaźnik `parent_span_id` wskazujący na rodzica, znacznik czasu startu i końca oraz słownik ustrukturyzowanych atrybutów (*attributes*). W systemach LLM oprócz czasu trwania atrybuty niosą krytyczny kontekst domenowy: dokładną wersję promptu (`prompt.version`, najlepiej powiązaną z hashem commita Git), identyfikator użytkownika i sesji (`user.id`, `session.id`), nazwę użytego modelu (`gen_ai.request.model`), liczbę tokenów wejściowych i wyjściowych oraz wyliczony koszt w dolarach.

```mermaid
flowchart TD
    Root["rag_request (trace_id=abc123, prompt.version=rag_v2)"]
    Ret["retrieval (docs_returned=2, 18 ms)"]
    LLM["llm_generate (claude-sonnet-4-6, 412 in / 80 out, 940 ms)"]
    Root --> Ret
    Root --> LLM
```

Ile kosztuje samo śledzenie? W dobrze skonfigurowanym produkcyjnym potoku OpenTelemetry (z asynchronicznym `BatchSpanProcessor`) narzut na CPU dla utworzenia trzech spanów wynosi poniżej 0,2 milisekundy, a pamięć bufora dla 1000 oczekujących spanów to rząd kilku megabajtów. Rzeczywisty koszt pojawia się dopiero po stronie magazynu danych i przesyłu sieciowego, jeśli bezmyślnie zapisujesz w atrybutach pełne załączniki PDF albo zrzuty obrazów Base64. Załóżmy, że twój system obsługuje 100 000 zapytań dziennie. Jeśli każdy trace ma średnio 4 KB metadanych i skróconych promptów, dzienny przyrost bazy to 400 MB, czyli około 12 GB miesięcznie — bez trudu utrzymasz to na jednej niedrogiej instancji Postgres/ClickHouse. Jeśli jednak dorzucisz do każdego spanu 250 KB surowego tekstu z 20 chunków RAG, magazyn urośnie do 25 GB dziennie (750 GB miesięcznie), co szybko przekroczy koszt samych wywołań taniego modelu.

Kiedy **nie** używać pełnego zapisu treści promptów w zewnętrznym systemie tracingu? Przede wszystkim wtedy, gdy pracujesz z niezanonimizowanymi danymi osobowymi (PII), tajemnicą medyczną lub finansową, a twój kolektor tracingu działa w chmurze zewnętrznego dostawcy bez odpowiedniej umowy powierzenia danych. W takiej sytuacji albo uruchamiasz tracing w własnej sieci prywatnej (*self-hosted* Langfuse w VPC), albo przed wysłaniem spanu przepuszczasz treść przez maskowanie PII (które zbudujesz w Module 11) i zapisujesz w atrybutach wyłącznie metadane techniczne: liczby tokenów, hashe dokumentów, czasy i wersje promptów.

> **W produkcji:** Najczęstsza cicha awaria w tracingu pod `asyncio` polega na zerwaniu propagacji kontekstu (*context propagation*). Jeśli przekażesz wywołanie do puli wątków albo kolejki roboczej bez przeniesienia bieżącego `contextvars.Context`, spany potomne odłączą się od rodzica i utworzą w panelu dziesiątki „osieroconych” śladów bez `session.id`. Dlatego zawsze pisz test jednostkowy sprawdzający `child.parent.span_id == root.context.span_id`.

## 2. Instrumentacja w standardzie OpenTelemetry z ręki

Zamiast od razu zamykać kod biznesowy w autorskich dekoratorach jednego dostawcy, warto oprzeć instrumentację o otwarty standard **OpenTelemetry (OTel)** oraz konwencje semantyczne *OpenTelemetry GenAI* (`gen_ai.request.model`, `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens`). Daje to dwie konkretne korzyści inżynierskie. Po pierwsze, ten sam kod bez jednej linijki zmian wysyła spany do **Langfuse**, **Arize Phoenix**, **Datadog**, **Grafana Tempo** albo lokalnego kolektora Jaeger — podmieniasz wyłącznie eksporter OTLP przy starcie aplikacji. Po drugie, w testach jednostkowych i CI możesz podpiąć wbudowany `InMemorySpanExporter`, który zbiera wszystkie zakończone spany do zwykłej listy w pamięci RAM bez stawiania żadnego serwera HTTP.

Zwróć uwagę na strukturę poniższego modułu [tracing_llm.py](code/01-tracing-otel/tracing_llm.py). Funkcja `utworz_tracer_testowy()` konfiguruje `TracerProvider` z synchronicznym `SimpleSpanProcessor` (w produkcji użyjesz asynchronicznego `BatchSpanProcessor`, ale w testach jednostkowych procesor synchroniczny gwarantuje deterministyczną dostępność spanów natychmiast po wyjściu z bloku `with`). Funkcja `obsluz_zapytanie_ze_sledzeniem(...)` otwiera nadrzędny span `rag_request`, wiąże z nim identyfikator sesji, użytkownika i wersję promptu, a następnie otwiera dwa spany potomne: `retrieval` oraz `llm_generate`. Dzięki menedżerowi kontekstu `with tracer.start_as_current_span(...)` OpenTelemetry automatycznie zapisuje w `contextvars` aktualnie aktywny span i ustawia go jako rodzica dla każdego kolejnego zagnieżdżonego wywołania.

```python
# plik: 01-tracing-otel/tracing_llm.py
"""Instrumentacja drzewa spanów OpenTelemetry (GenAI conventions) pod Langfuse / OTLP."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter


@dataclass(frozen=True, slots=True)
class WynikSledzonegoZapytania:
    odpowiedz: str
    trace_id: str
    koszt_usd: float


def utworz_tracer_testowy() -> tuple[trace.Tracer, InMemorySpanExporter]:
    """Konfiguruje lekki TracerProvider OTel zapisujący spany w pamięci (zero sieci w CI)."""
    eksporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(eksporter))
    return provider.get_tracer("llm_engineer.rag_service"), eksporter


def obsluz_zapytanie_ze_sledzeniem(
    tracer: trace.Tracer,
    *,
    session_id: str,
    user_id: str,
    prompt_version: str,
    pytanie: str,
    dokumenty: list[str],
) -> WynikSledzonegoZapytania:
    """Tworzy hierarchiczny trace: root `rag_request` -> `retrieval` + `llm_generate`."""
    with tracer.start_as_current_span("rag_request") as root_span:
        root_span.set_attribute("session.id", session_id)
        root_span.set_attribute("user.id", user_id)
        root_span.set_attribute("prompt.version", prompt_version)

        with tracer.start_as_current_span("retrieval") as ret_span:
            ret_span.set_attribute("rag.query_len", len(pytanie))
            ret_span.set_attribute("rag.docs_returned", len(dokumenty))

        with tracer.start_as_current_span("llm_generate") as llm_span:
            tokeny_in = 400 + sum(len(d) // 4 for d in dokumenty)
            tokeny_out = 80
            koszt = round((tokeny_in / 1_000_000) * 3.0 + (tokeny_out / 1_000_000) * 15.0, 6)
            llm_span.set_attribute("gen_ai.request.model", "claude-sonnet-4-6")
            llm_span.set_attribute("gen_ai.usage.input_tokens", tokeny_in)
            llm_span.set_attribute("gen_ai.usage.output_tokens", tokeny_out)
            llm_span.set_attribute("gen_ai.cost_usd", koszt)
            odpowiedz = f"Odpowiedź na podstawie {len(dokumenty)} źródeł [1]."

        root_span.set_attribute("gen_ai.total_cost_usd", koszt)
        trace_id = format(root_span.get_span_context().trace_id, "032x")
        return WynikSledzonegoZapytania(odpowiedz=odpowiedz, trace_id=trace_id, koszt_usd=koszt)


def podsumuj_taksonomie_bledow(etykiety_awarii: list[str]) -> list[tuple[str, int, float]]:
    """Zlicza i sortuje tryby awarii (Error Analysis), aby priorytetyzować poprawki wg wpływu."""
    if not etykiety_awarii:
        return []
    lacznie = len(etykiety_awarii)
    licznik = Counter(etykiety_awarii)
    return [
        (kategoria, ile, round((ile / lacznie) * 100.0, 1))
        for kategoria, ile in licznik.most_common()
    ]
```

Zwróć uwagę na bardzo praktyczny szczegół w przedostatniej linii `obsluz_zapytanie_ze_sledzeniem`: zwracamy `trace_id` (32-znakowy hex zgodny ze standardem W3C Trace Context) wewnątrz obiektu `WynikSledzonegoZapytania`. Dzięki temu warstwa API `FastAPI` może odesłać ten identyfikator klientowi w nagłówku `X-Trace-Id` albo zapisać go przy przycisku kciuka w górę / w dół w interfejsie użytkownika. Kiedy użytkownik kliknie „odpowiedź niepoprawna”, zgłoszenie ląduje w bazie z gotowym linkiem dokładnie do tego jednego drzewa spanów.

Jak przetestować samą telemetrię, żeby nikt przypadkiem nie usunął atrybutu `prompt.version` podczas refaktoryzacji? W [test_tracing_llm.py](code/01-tracing-otel/test_tracing_llm.py) sprawdzamy nie tylko liczbę spanów, lecz także relację rodzic–dziecko (`retrieval.parent.span_id == root.context.span_id`) oraz obecność kluczowych atrybutów kosztu i wersji promptu.

```python
# plik: 01-tracing-otel/test_tracing_llm.py
"""Testy drzewa spanów OpenTelemetry (relacje parent-child, atrybuty GenAI) i Error Analysis."""

from __future__ import annotations

from tracing_llm import (
    obsluz_zapytanie_ze_sledzeniem,
    podsumuj_taksonomie_bledow,
    utworz_tracer_testowy,
)


def test_drzewo_spanow_otel_zachowuje_hierarchie_i_atrybuty_kosztu() -> None:
    tracer, eksporter = utworz_tracer_testowy()
    wynik = obsluz_zapytanie_ze_sledzeniem(
        tracer,
        session_id="sess-77",
        user_id="u-42",
        prompt_version="rag_v2@a1b2c3",
        pytanie="Jaki jest czas reakcji SLA?",
        dokumenty=["SLA B2B: P0 15 min", "Regulamin płatności 14 dni"],
    )

    spany = eksporter.get_finished_spans()
    assert len(spany) == 3

    po_nazwie = {s.name: s for s in spany}
    root = po_nazwie["rag_request"]
    retrieval = po_nazwie["retrieval"]
    llm = po_nazwie["llm_generate"]

    # Wszystkie 3 spany muszą mieć ten sam trace_id, a dzieci wskazywać na root jako rodzica!
    assert root.context is not None
    assert retrieval.parent is not None and retrieval.parent.span_id == root.context.span_id
    assert llm.parent is not None and llm.parent.span_id == root.context.span_id
    assert format(root.context.trace_id, "032x") == wynik.trace_id

    # Weryfikacja atrybutów GenAI i wersji promptu
    assert (root.attributes or {})["prompt.version"] == "rag_v2@a1b2c3"
    assert (llm.attributes or {})["gen_ai.request.model"] == "claude-sonnet-4-6"
    assert float(str((llm.attributes or {})["gen_ai.cost_usd"])) == wynik.koszt_usd


def test_taksonomia_bledow_sortuje_najczestsze_awarie() -> None:
    awarie = [
        "brak_dokumentu_rag",
        "halucynacja_cytowania",
        "brak_dokumentu_rag",
        "brak_dokumentu_rag",
        "bledny_json",
    ]
    raport = podsumuj_taksonomie_bledow(awarie)
    assert raport[0] == ("brak_dokumentu_rag", 3, 60.0)
    assert raport[1][1] == 1
```

## 3. Podpięcie self-hosted Langfuse przez OTLP

**Langfuse** jest obecnie jednym z najpopularniejszych open-source'owych narzędzi do obserwowalności LLM (licencja MIT dla rdzenia), ponieważ rozumie strukturę konwersacji, potrafi renderować prompty z rolami `system`/`user`/`assistant`, automatycznie przelicza koszty na podstawie aktualnych cenników modeli i pozwala podpinać ręczne oceny (Scores) oraz zbiory ewaluacyjne bezpośrednio do historycznych trace'ów. Od wersji v3 Langfuse natywnie udostępnia endpoint **OTLP/HTTP** (`/api/public/otel/v1/traces`), co oznacza, że ten sam `TracerProvider` z poprzedniej sekcji możesz w produkcji podpiąć do Langfuse bez przepisywania logiki biznesowej.

W naszym głównym pliku [docker-compose.yml](../docker-compose.yml) przygotowaliśmy usługę Langfuse pod profilem `observability`, aby nie obciążała RAM-u wtedy, gdy pracujesz nad samym Pythonem. Aby wysłać spany OpenTelemetry do lokalnej instancji Langfuse, zamieniasz w kodzie startowym aplikacji `SimpleSpanProcessor(InMemorySpanExporter())` na `BatchSpanProcessor(OTLPSpanExporter(...))` z nagłówkiem `Authorization: Basic <base64(LANGFUSE_PUBLIC_KEY:LANGFUSE_SECRET_KEY)>` skierowanym pod `http://localhost:3000/api/public/otel/v1/traces`.

> **[TODO: DOCKER]** i **[TODO: LIVE-API]** (`API-10-01` w [TODO_LIVE_API.md](../TODO_LIVE_API.md)): W Fazie 1 nie uruchamialiśmy kontenera Langfuse (brak zainstalowanego Dockera na maszynie) ani nie wysyłaliśmy live trace'ów z trzech dostawców Frontier. W Fazie 2 uruchomisz `docker compose --profile observability up -d`, wygenerujesz klucze projektu w panelu `http://localhost:3000` i zweryfikujesz pełne drzewo spanów w UI Langfuse.

## 4. Error Analysis i budowa Golden Dataset

Posiadanie pięknych wykresów w Langfuse samo w sobie nie poprawia jakości produktu. Przełom następuje dopiero wtedy, gdy zamieniasz surowe ślady w **Error Analysis** (analizę trybów awarii). W praktyce seniorskiej proces ten ma bardzo konkretny rytm i nie wymaga na starcie skomplikowanego uczenia maszynowego — wymaga systematycznego przeczytania 50 do 100 prawdziwych trace'ów z produkcji lub pilotażu.

Podczas pierwszego przeglądu otwierasz kolejne ślady w arkuszu albo widoku adnotacji Langfuse i stosujesz tzw. **otwarte kodowanie** (ang. *open coding*): dla każdego nieudanego przypadku zapisujesz jednym krótkim zdaniem, *co dokładnie poszło nie tak*, nie próbując jeszcze wciskać błędu do wymyślonej z góry listy. Po przejrzeniu 50–100 śladów grupujesz podobne notatki w 5–8 rozłącznych kategorii, czyli **taksonomię trybów awarii** (ang. *taxonomy of failure modes*): na przykład `brak_dokumentu_rag`, `halucynacja_cytowania`, `bledny_json`, `zbyt_wysoka_latencja`, `wyciek_tonu_nieformalnego`. Następnie zliczasz udział procentowy każdej kategorii — dokładnie tak, jak robi to funkcja `podsumuj_taksonomie_bledow` w naszym kodzie.

Dlaczego ta prosta tabelka z procentami jest tak wartościowa finansowo i czasowo? Wyobraź sobie zespół, który przez dwa tygodnie szlifuje prompt systemowy i przechodzi na droższy model za \$15 za milion tokenów wyjściowych, próbując „zmniejszyć halucynacje”. Kiedy jednak ten sam zespół uruchamia Error Analysis na 100 nieudanych zapytaniach, nagle okazuje się, że 62% awarii to `brak_dokumentu_rag` (wyszukiwarka w ogóle nie dostarczyła właściwego paragrafu do kontekstu!), 18% to `bledny_json`, a faktyczna halucynacja przy poprawnym kontekście stanowi zaledwie 9%. Żaden droższy model nie naprawi brakującego dokumentu — zmiana strategii chunkingu z Modułu 6 da sześciokrotnie większy zwrot z inwestycji za ułamek kosztu.

Z tych samych zweryfikowanych przypadków powstaje twój **Golden Dataset** (zbiór referencyjny): wersjonowany plik JSONL (lub dataset w Langfuse) zawierający 50–100 reprezentatywnych zapytań wraz z oczekiwanymi dokumentami źródłowymi (`expected_doc_ids`), krytycznymi faktami, które muszą lub nie mogą pojawić się w odpowiedzi, oraz trudnymi przypadkami brzegowymi (*edge cases*, np. pytania, na które w bazie wiedzy nie ma odpowiedzi i model *musi* odmówić). Złota zasada mówi, że każda poważna awaria naprawiona na produkcji trafia jako jeden nowy wiersz do Golden Datasetu — dokładnie tak samo, jak w klasycznym programowaniu po naprawie błędu dopisujesz test regresyjny.

> **Pułapka:** Nie buduj Golden Datasetu wyłącznie z syntetycznych pytań wymyślonych przez ten sam model LLM, który później oceniasz. Syntetyczne pytania są zazwyczaj zbyt grzeczne, poprawne gramatycznie i za bardzo przypominają rozkład treningowy modelu — w efekcie twój wynik w testach wynosi 98%, a prawdziwi użytkownicy wpisujący skróty, literówki i wielowątkowe pytania łamią system pierwszego dnia.

## Ćwiczenia

1. **Rozszerzenie drzewa spanów:** Dodaj do `obsluz_zapytanie_ze_sledzeniem` trzeci span potomny `rerank` pomiędzy `retrieval` a `llm_generate` z atrybutami `rag.rerank_model` oraz `rag.docs_kept`. Zaktualizuj test w `test_tracing_llm.py`, aby weryfikował `len(spany) == 4` i relację `rerank.parent.span_id == root.context.span_id`.
2. **Analiza decyzji (diagnoza):** Twój system obsługuje 200 000 zapytań dziennie. Zespół dodał logowanie pełnej listy 15 chunków RAG (średnio 8 KB każdy) do atrybutów każdego spanu `retrieval`. Policz dzienny i miesięczny przyrost objętości danych telemetrycznych oraz zaproponuj, jak przeprojektować atrybuty spanu, aby zachować 100% możliwości debugowania przy koszcie magazynu niższym o ponad 95%.

<details><summary>Rozwiązania referencyjne</summary>

1. Wewnątrz `with tracer.start_as_current_span("rag_request") as root_span:` dodaj blok:
   ```python
   with tracer.start_as_current_span("rerank") as rerank_span:
       rerank_span.set_attribute("rag.rerank_model", "rerank-v3.5")
       rerank_span.set_attribute("rag.docs_kept", min(len(dokumenty), 5))
   ```
   W teście pobierz `rerank = po_nazwie["rerank"]` i dodaj asercję `assert rerank.parent is not None and rerank.parent.span_id == root.context.span_id`.

2. Obliczenie: 15 chunków × 8 KB = 120 KB na zapytanie. Przy 200 000 zapytań dziennie daje to `200 000 × 120 KB ≈ 24 GB/dzień`, czyli około **720 GB miesięcznie** samego tekstu z wyszukiwarki (bez indeksów bazy). Rozwiązanie: w atrybutach spanu `retrieval` zapisuj wyłącznie listę identyfikatorów `chunk_id`, ich hashe SHA-256 i wyniki punktowe (`scores`) — to ok. 0,5 KB zamiast 120 KB (spadek o ~99,6%). Pełną treść chunków możesz zawsze odtworzyć po `(chunk_id, sha256)` z bazy dokumentów albo zapisywać pełny zrzut wyłącznie dla 1% próbki ruchu (*head/tail sampling*) oraz dla 100% żądań zakończonych błędem lub negatywną oceną użytkownika.

</details>

## Ściągawka

| Element obserwowalności | Co zapisywać zawsze | Czego unikać |
| :--- | :--- | :--- |
| Root span (`rag_request`) | `session.id`, `user.id`, `prompt.version`, `gen_ai.total_cost_usd` | Niezanonimizowanego PII w zewnętrznym SaaS |
| Span wyszukiwania (`retrieval`) | `chunk_ids`, `scores`, `rag.docs_returned`, czas ms | Kopiowania całych dokumentów PDF do każdego spanu |
| Span modelu (`llm_generate`) | `gen_ai.request.model`, `input_tokens`, `output_tokens`, `cost_usd` | Używania `SimpleSpanProcessor` na ruchu produkcyjnym |
| Error Analysis | 50–100 realnych trace'ów, otwarte kodowanie, Pareto (%) | Zgadywania przyczyn awarii bez czytania danych |

## Podsumowanie

1. Zwykłe logi tekstowe nie wystarczają do debugowania systemów LLM, bo większość błędów merytorycznych zwraca kod HTTP `200 OK`; potrzebujesz hierarchicznego drzewa spanów wiążącego wyszukiwanie, narzędzia i koszt generacji pod jednym `trace_id`.
2. Oparcie instrumentacji o standard OpenTelemetry (`gen_ai.*`) pozwala testować telemetrię deterministycznie w pamięci (`InMemorySpanExporter`), a w produkcji wysyłać ją bez zmian w kodzie biznesowym do self-hosted Langfuse przez OTLP.
3. Systematyczny *Error Analysis* na 50–100 prawdziwych śladach oraz taksonomia trybów awarii pokazują, które ogniwo potoku odpowiada za większość porażek, chroniąc zespół przed kosztowną optymalizacją niewłaściwego komponentu.

---

**Poprzednia lekcja:** [Moduł 10, Lekcja 3: Pamięć warstwowa, Durable Execution i realny Sandboxing kontenerowy](../10-harness-multi-agent-pamiec-i-durable-execution/03-pamiec-warstwowa-durable-execution-i-sandboxing.md) · **Następna lekcja:** [2. Metryki RAG, Cohen's kappa dla LLM-as-a-Judge i Eval Gate w CI/CD](02-metryki-rag-cohens-kappa-i-ci-eval-gate.md) · [Spis treści modułu](README.md) · [Spis treści serii](../README.md)
