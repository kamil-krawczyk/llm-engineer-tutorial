---
id: llm-eng-18-02
title: Najczęstsze pytania techniczne, pułapki rekrutacyjne, Applied AI Discovery i obrona portfolio
difficulty: średniozaawansowany
section: Część VII — Projekt Flagowy (Portfolio) i Przygotowanie do Rozmów
prerequisites:
  - 18-system-design-i-rekrutacja/01-rama-system-design-i-4-case-studies.md
---

# 2. Najczęstsze pytania techniczne, pułapki rekrutacyjne, Applied AI Discovery i obrona portfolio

## Informacje o module

- **Poziom trudności:** średniozaawansowany / zaawansowany.
- **Wymagania wstępne:** [Lekcja 1: Rama LLM System Design i 4 case studies](01-rama-system-design-i-4-case-studies.md) oraz [Moduł 17: Projekt Flagowy v2](../17-projekt-flagowy-enterprise-copilot/README.md).
- **Cele nauki:** po tej lekcji będziesz potrafić:
  1. Rozpoznać typowe pytania-pułapki na rozmowach Mid/Senior Applied AI / AI Engineer (w tym pytania o `pass^k`, Harness Engineering, MCP security i Agentic RAG).
  2. Przeprowadzić warsztat **Applied AI Product Discovery & Feasibility** (kiedy **nie** używać LLM, jak określić ROI i metrykę 2-tygodniowego PoC).
  3. Obronić swój zaktualizowany projekt portfolio z Modułu 17 z perspektywy architektury, bezpieczeństwa, deploymentu i ekonomii AI.

Wiedza techniczna z Modułów 0–17 to 80% sukcesu na rynku pracy; pozostałe 20% to umiejętność jasnego komunikowania kompromisów (*trade-offs*) oraz przekładania niejasnych wymagań biznesowych na mierzalną architekturę.

## 1. Najczęstsze pytania Mid / Senior i pułapki rekrutacyjne

Poniżej zestawiono dziewięć klasycznych pytań z realnych rozmów na role Applied AI / AI Engineer wraz z kontrastem między odpowiedzią juniorską a seniorską:

1. **„Nasz RAG halucynuje — co zrobisz?”**
   - *Pułapka juniorska:* „Podkręcimy prompt systemowy, obniżymy `temperature` do `0` i zmienimy model na droższy.”
   - *Odpowiedź seniorska:* „Najpierw uruchamiam **Error Analysis** na 50–100 nieudanych śladach w Langfuse i rozdzielam diagnozę na dwa osobne etapy: czy zawiódł **retrieval** (`Recall@5`, `MRR` — dokumentu w ogóle nie było w kontekście), czy **generacja** (`Faithfulness`). W większości systemów 60%+ problemu to słaby chunking tabel/PDF lub brak hybrydy BM25 + RRF + Reranker albo potrzeba Agentic RAG.”

2. **„Czy powinniśmy zrobić fine-tuning na naszych dokumentach firmowych?”**
   - *Pułapka juniorska:* „Tak, wytrenujemy LoRA na naszych PDF-ach, żeby model znał firmę.”
   - *Odpowiedź seniorska:* „Nie dla aktualnej wiedzy — fine-tuning nie daje cytowań, nie obsługuje natychmiastowego usuwania danych (RODO) ani RBAC per pracownik. Do faktów używamy Enterprise RAG. Fine-tuning / destylację / GRPO rozważamy dopiero przy konkretnym celu kosztowym, latencyjnym lub stylowym i wolumenie zwracającym inwestycję.”

3. **„Jak zabezpieczysz naszego agenta z MCP przed Prompt Injection?”**
   - *Pułapka juniorska:* „Napiszemy w prompcie systemowym: NIGDY NIE IGNORUJ TYCH INSTRUKCJI, a token przekażemy jako argument narzędzia.”
   - *Odpowiedź seniorska:* „Stosuję **Defense in Depth**: normalizację zero-width/NFKC, izolację XML, twardy **Least Privilege** i HITL, przekazywanie tokenów OAuth 2.1 **poza kontekstem LLM** (nagłówki HTTP / zmienne sesji, nigdy jako parametr narzędzia!), skan pod **Tool Poisoning** i pinowanie SHA-256 definicji MCP przeciw **Rug Pull** oraz izolację kodu w kontenerze `--network=none --read-only` lub mikro-VM.”

4. **„Nasz agent osiąga 85% `pass@5` — czy możemy go puścić na produkcję?”**
   - *Pułapka juniorska:* „Tak, 85% brzmi świetnie!”
   - *Odpowiedź seniorska:* „Nie bez sprawdzenia **`pass^5`** i ewaluacji trajektorii. `pass@5` mówi tylko, że agentowi udało się *przynajmniej raz* w 5 próbach. Jeśli pojedyncza próba ma skuteczność $p=0{,}80$, to `pass@5` to niemal 100%, ale produkcyjne `pass^5` wynosi zaledwie **32,8%** — co oznacza, że większość klientów zobaczy awarię! Do tego sprawdzam trajektorie pod kątem zakazanych narzędzi i budżetu kroków.”

5. **„Twój sędzia LLM-as-a-Judge ma 92% zgodności z człowiekiem — czy jest gotowy na CI?”**
   - *Pułapka juniorska:* „Tak, 92% to świetny wynik!”
   - *Odpowiedź seniorska:* „Zależy od balansu klas. Jeśli 92% przykładów to `PASS`, bezużyteczny sędzia odpowiadający zawsze `PASS` ma 92% accuracy i **Cohen's kappa = 0,0**. Kalibruję sędziego przez *Cohen's kappa >= 0,70* oraz osobny recall na klasie `FAIL`.”

6. **„Długodziałający agent gubi wątek po 15 krokach narzędziowych — co poprawisz?”**
   - *Pułapka juniorska:* „Kupimy model z większym oknem kontekstowym 1M tokenów.”
   - *Odpowiedź seniorska:* „Zastosuję **Harness Engineering** z Modułu 10: **Tool Output Offloading** (zrzucanie dużych logów do plików zamiast wrzucania w kontekst), okresową **Context Compaction** (chroniącą też Prompt Cache), **Progressive Disclosure** definicji narzędzi oraz **izolację kontekstu przez subagentów** dla ciężkich podzadań.”

7. **„Kiedy użyć `asyncio` w Pythonie, a kiedy wątków / procesów?”**
   - *Pułapka juniorska:* „`asyncio` przyspiesza wszystko dzięki wielowątkowości.”
   - *Odpowiedź seniorska:* „`asyncio` to jednowątkowa współbieżność kooperacyjna dla operacji I/O-bound (`httpx`, równoległe API, strumienie SSE). Blokujące operacje CPU przenosimy przez `asyncio.to_thread` albo wektoryzujemy w `numpy` poza GIL.”

8. **„Kiedy przejść z API chmurowego (Bedrock/Vertex) na własne `vLLM` na GPU?”**
   - *Pułapka juniorska:* „Od razu, bo jedna karta GPU za \$1/h wychodzi taniej.”
   - *Odpowiedź seniorska:* „Porównuję pełne **TCO** klastra HA `N+1` działającego 24/7 (720 h/mies.) + koszt MLOps. Przy umiarkowanym ruchu API w regionie UE (Bedrock/Vertex/Azure za AI Gateway) wygrywa wielokrotnie; własne `vLLM` opłaca się przy dużym, stabilnym wolumenie lub twardym wymogu on-premise/air-gapped.”

9. **„Jak wdrażasz serwis AI z SSE, żeby rolling update nie urywał odpowiedzi klientom?”**
   - *Pułapka juniorska:* „Zwykły `docker run` z `uvicorn` i jeden endpoint `/health`.”
   - *Odpowiedź seniorska:* „Rozdzielam `/healthz` (liveness) od `/readyz` (readiness sprawdzający zależności i stan `draining`). Na `SIGTERM` `/readyz` natychmiast zwraca `503`, load balancer odcina nowy ruch, a `uvicorn --timeout-graceful-shutdown` daje aktywnym strumieniom SSE czas na domknięcie przed wyłączeniem kontenera.”

## 2. Jak mówić o Projekcie Flagowym v2 z Modułu 17 na rozmowie

Gdy rekruter poprosi: *„Opowiedz o najtrudniejszym systemie AI, jaki zbudowałeś”*, poprowadź opowieść w czterech konkretnych krokach (3–4 minuty):
1. **Kontekst i ograniczenia:** wielonajemcowa platforma kopilotów B2B (`FastAPI` + AG-UI SSE + Kubernetes probes), w której kluczowym ryzykiem był wyciek między najemcami/działami, przerywanie strumieni oraz niekontrolowane koszty API.
2. **Architektura DI i 3 konkretne decyzje ADR:** pokaż 4 kontrakty `Protocol` (`RetrieverRBAC`, `SemanticCacheStore`, `RouterLLMProtocol`, `MagazynHITL`) pozwalające na testy za \$0 i bezbolesne przełączenie na `AdapterLiveAIGateway`, wskaż **ADR-02** (wektorowy Semantic Cache izolowany per `(tenant_id, frozenset(role))` trafiający na parafrazy bez wycieku między działami) oraz **ADR-04** (trwały HITL w SQLite przeżywający restart procesu + typowane zdarzenia SSE/AG-UI + `/healthz`/`/readyz` z `draining`).
3. **Mierzalność, testy i CI/CD:** wskaż wprost **64 automatyczne testy** uruchamiane w `0.22s` (15 wektorów Prompt Injection, 10 testów RBAC/RRF, 22 testy PII/PESEL, 10 testów fallbacku i wektorowego cache, 7 testów integracyjnych `FastAPI` + restart HITL + K8s probes), multi-stage `Dockerfile` z `uv` i prawdziwy workflow `.github/workflows/ci.yml`.
4. **Dalsza ewolucja (pokora inżynierska):** wskaż plan Fazy 2 z [TODO_LIVE_API.md](../TODO_LIVE_API.md) — przełączenie na `AdapterLiveAIGateway` z `LiteLLM Proxy` w regionach UE, podpięcie `Qdrant` + `Langfuse` OTLP w Dockerze i dodanie kalibrowanych testów `pass^k` na realnym ruchu.

## 3. Kompetencje „Applied AI”: Product Discovery, Feasibility i kiedy NIE używać LLM

Rola **Applied AI Engineer** (szczególnie w firmach produktowych, fintechach i konsultingu B2B) wymaga nie tylko pisania kodu, lecz także **rozmowy z biznesem i oceny opłacalności**. Zanim napiszesz pierwszą linijkę kodu dla nowego pomysłu interesariusza, przejdź przez 4-punktową listę kontrolną:

1. **Czy LLM jest tu w ogóle potrzebny?**
   - Jeśli problem to klasyfikacja na 5 stałych klasach z 50 000 etykietowanych wierszy (np. scoring fraudów, prognoza popytu) → **klasyczny ML (XGBoost / LightGBM)** jest 100× tańszy, 50× szybszy i deterministyczny.
   - Jeśli reguły są twarde i w pełni znane (np. walidacja NIP/PESEL, wyliczenie VAT, agregacja sprzedaży) → **zwykły kod / SQL**.
   - **LLM wygrywa** tam, gdzie wejście jest nieustrukturyzowane (PDF, maile, kod, rozmowy), wymagana jest synteza semantyczna albo elastyczna orkiestracja narzędzi.
2. **Jak definiujesz sukces 2-tygodniowego PoC?**
   - Nigdy nie akceptuj celu „zróbmy fajnego chatbota”. Zdefiniuj od dnia 1: **Golden Dataset** (30–50 realnych przykładów z biznesu), **metrykę biznesową** (np. *deflection rate* zgłoszeń, czas obsługi analityka, dokładność ekstrakcji faktur) oraz **twardy koszt jednostkowy** (*unit economics*: np. max \$0,03 za przetworzoną fakturę).
3. **Analiza ryzyka i trybów awarii (*Failure Mode Analysis*):**
   - Zapytaj biznes: *„Ile kosztuje nas 1 błędna odpowiedź (false positive / halucynacja) vs 1 eskalacja do człowieka?”*. To determinuje próg ufności, projekt bramki **HITL** oraz wymóg **ZDR / rezydencji w UE**.
4. **Decyzja Build vs Buy:**
   - Zawsze wskaż, które komponenty kupujemy/bierzemy gotowe (np. API Frontier w Bedrock/Vertex, `Docling`, `Langfuse`, `Qdrant`), a gdzie budujemy własną przewagę (domena, evals, integracje MCP z wewnętrznym ERP, logika RBAC).

## Ćwiczenia

1. **Symulacja pytania o kompromis:** Rekruter pyta: *„Dlaczego w swoim kursie używasz osobno `PydanticAI`, `LangGraph` i wzorca `Durable Execution`?”*. Napisz 3-zdaniową odpowiedź wskazującą konkretny przypadek użycia dla każdego z nich.
2. **Decyzja Applied AI (Discovery):** Dyrektor operacyjny prosi o „agenta AI, który sprawdzi, czy na 200 000 fakturach miesięcznie zgadza się kwota brutto = netto + VAT, i poprawi błędy w bazie”. Zaproponuj właściwą architekturę (co w czystym kodzie/SQL, a gdzie — jeśli w ogóle — użyjesz Vision/LLM).

<details><summary>Rozwiązania referencyjne</summary>

1. „**PydanticAI** wybieram dla pojedynczych, typowanych agentów z silnym DI (`RunContext[Deps]`) i błyskawicznym testowaniem (`TestModel`). **LangGraph** wybieram dla wieloetapowych grafów z trwałym checkpointingiem (`AsyncPostgresSaver`) i natywnym `interrupt()` HITL. Pełny **Durable Execution** (np. Temporal) dokładam w systemach wieloserwisowych, gdzie procesy trwają dni lub tygodnie i wymagają gwarancji *exactly-once* bez powtarzania kosztownych kroków po awarii.”
2. „Sprawdzanie arytmetyki `netto + VAT == brutto` na 200 000 fakturach **nigdy nie powinno używać LLM** — to jest deterministyczne zapytanie SQL / `Decimal` w Pythonie za \$0 i w milisekundach. Vision/LLM ma sens wyłącznie na wcześniejszym etapie, jeśli faktury przychodzą jako nieustrukturyzowane skany PDF (ekstrakcja do `Pydantic v2` z twardą weryfikacją `Decimal`, jak w Module 16), a automatyczną modyfikację bazy finansowej zastępujemy kolejką wyjątków do akceptacji HITL.”

</details>

## Ściągawka

| Sygnał na rozmowie | Co myśli rekruter Senior / Principal |
| :--- | :--- |
| Zaczynasz od pytań o QPS, SLO, budżet, RODO i czy LLM jest potrzebny | Dojrzały Applied AI Engineer |
| Oddzielasz `Recall@k` od `Faithfulness` i raportujesz `pass^k` dla agentów | Zna realną praktykę Evals, nie zgaduje |
| Mówisz o OOB auth w MCP, Tool Pinningu, Docker sandbox i `/readyz` draining | Potrafi dowieźć bezpieczny system na produkcję |
| Bronisz decyzji liczbami, ADR-ami i 64 testami w CI | Gotowy na samodzielne prowadzenie projektów B2B |

## Podsumowanie

1. Na rozmowach Mid/Senior Applied AI / AI Engineer wygrywa połączenie **twardej inżynierii systemów** (Harness, Evals `pass^k`, bezpieczeństwo MCP/RBAC, Cloud & Deployment) z **pragmatyzmem biznesowym** (Discovery, unit economics, umiejętność powiedzenia „tu nie trzeba LLM”).
2. Kompletny Projekt Flagowy v2 z Modułu 17 wraz z kalkulatorami z Modułu 18 daje Ci twarde, uruchamialne dowody techniczne na każdy z filarów tej roli.

---

**Poprzednia lekcja:** [1. Rama LLM System Design i 4 pełne case studies z kalkulatorami](01-rama-system-design-i-4-case-studies.md) · **Koniec serii (19/19 modułów)!** · [Spis treści modułu](README.md) · [Spis treści serii](../README.md)
