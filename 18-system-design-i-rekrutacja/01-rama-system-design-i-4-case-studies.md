---
id: 15-01-rama-system-design-i-4-case-studies
title: Rama LLM System Design i 4 pełne case studies z kalkulatorami
difficulty: zaawansowany
section: Część VII — Projekt Flagowy (Portfolio) i Przygotowanie do Rozmów
prerequisites:
  - 17-projekt-flagowy-enterprise-copilot/01-architektura-adr-i-wdrozenie-enterprise-copilot.md
---

# 1. Rama LLM System Design i 4 pełne case studies z kalkulatorami

## Informacje o module

- **Poziom trudności:** zaawansowany (poziom Mid → Senior).
- **Wymagania wstępne:** ukończone [Moduły 0–17](../README.md). Ten moduł działa w 100% na żywo lokalnie bez żadnych zewnętrznych kluczy API.
- **Cele nauki:** po tej lekcji będziesz potrafić:
  1. Poprowadzić 45-minutową rozmowę *LLM System Design* według ustrukturyzowanej, 5-etapowej ramy, zamiast chaotycznie rysować klocki na tablicy.
  2. Zaprojektować i obronić liczbami cztery klasyczne systemy rekrutacyjne: 100k zgłoszeń/dzień (FinOps), 5k-osobowy RAG z RBAC/ZDR, inżynierskiego agenta MCP z sandboxingiem oraz głosowego agenta call-center (< 800 ms).
  3. Użyć zweryfikowanych kalkulatorów w Pythonie do szybkich obliczeń QPS, oszczędności routingu, liczby kart GPU z redundancją `N+1` oraz budżetu latencji głosowej.

Podczas 45-minutowej rozmowy *System Design* na stanowisko Mid/Senior AI Engineer rekruter nie sprawdza, czy znasz na pamięć nazwy wszystkich klas z jednego frameworka. Sprawdza, czy potrafisz **postawić właściwe pytania na początku**, policzyć rząd wielkości kosztów i przepustowości na serwetce (*back-of-the-envelope*), wybrać najprostszy wzorzec wystarczający do zadania oraz przewidzieć awarie produkcyjne, bezpieczeństwo i ewaluację **zanim** narysujesz pierwszy komponent.

## 1. 45-minutowa rama odpowiedzi na LLM System Design

Podziel 45 minut na pięć przewidywalnych bloków czasowych:
1. **Minuty 0–5 — Wymagania funkcjonalne i niefunkcjonalne:** zanim narysujesz cokolwiek, doprecyzuj z rekruterem cztery twarde liczby: wolumen (zapytań dziennie i mnożnik szczytu), budżet latencji (TTFT i czas całkowity), budżet finansowy na zapytanie/miesiąc oraz wymagania prywatności i zgodności (PII, RBAC, ZDR, rezydencja w UE).
2. **Minuty 5–10 — Szacunki na serwetce (*Back-of-the-Envelope*):** przelicz ruch dzienny na średnie i szczytowe QPS (`zgloszen / 86 400 × 3`), oszacuj koszt bazowy na jednym modelu Frontier i pokaż, gdzie leży główne wąskie gardło (koszt, latencja, uprawnienia albo bezpieczeństwo narzędzi).
3. **Minuty 10–25 — Architektura wysokopoziomowa i dobór wzorca:** świadomie wybierz najprostszy wzorzec z drabiny: **Prompt + Structured Output → RAG → Deterministyczny Workflow → Agent z MCP/HITL → Destylacja / Fine-tuning**. Każda strzałka na diagramie powinna mieć konkretny powód istnienia.
4. **Minuty 25–37 — Deep-dive w dwa najtrudniejsze miejsca:** wejdź głęboko w dwa elementy krytyczne dla danego case'u (np. pre-filtering RBAC + weryfikacja cytowań, izolacja cache, sandboxing kodu albo *barge-in* na WebSocketach).
5. **Minuty 37–45 — Evals, Obserwowalność i Bezpieczeństwo od Dnia 1:** nazwij metryki (Recall@5, MRR, Cohen's kappa, CI Eval Gate), opisz tracing OTel/Langfuse i wskaż konkretne zagrożenia z OWASP LLM Top 10 wraz z planem degradacji przy awarii dostawcy API.

## 2. Cztery pełne case studies z liczbami i decyzjami ADR

### Case 1: Automatyzacja obsługi 100 000 zgłoszeń klientów dziennie (FinOps)

- **Liczby:** 100 000 zgłoszeń/dzień = `1,16` śr. QPS, `3,47` szczytowe QPS (`3×`). Naiwne przepuszczenie całości przez model Frontier (\$0,008/zgłoszenie) kosztuje **\$24 000/miesiąc**.
- **Architektura i ADR:** przed LLM stawiamy **Semantic Cache** w Redisie (30% trafień za \$0), następnie lekki klasyfikator/router kieruje 80% prostych zgłoszeń do taniego modelu (\$0,0005), a tylko 20% trudnych do modelu Frontier; ponadto 40% zgłoszeń asynchronicznych (np. podsumowania nocne i kategoryzacja maili) trafia na **Batch API** (-50% ceny).
- **Wynik liczbowy:** koszt spada z **\$24 000/mies.** do **\$3 360/mies.** (**86% oszczędności**!). Jeśli wolumen urośnie 3×, uruchamiamy destylację z Modułu 13.

### Case 2: Prawniczy / medyczny RAG dla 5000 pracowników (RBAC, Cytowania, ZDR)

- **Wymagania:** zero wycieków uprawnień między działami/klientami, 100% weryfikowalnych cytowań, brak zapisywania danych w logach zewnętrznych (ZDR + region UE).
- **Architektura i ADR:**
  - Ingestia przez **Docling** (zachowanie tabel i paragrafów) + chunking hierarchiczny *parent-child* + indeksowanie przyrostowe po SHA-256 (Moduł 6).
  - Wyszukiwanie hybrydowe (`pgvector` + BM25/FTS + RRF + Reranker) z **twardym pre-filteringiem RBAC/ACL** w zapytaniu SQL/Qdrant przed rankingiem (Moduł 7).
  - **PII Vault** przed wyjściem do regionalnego endpointu UE (Vertex AI / Bedrock z ZDR) + weryfikator cytowań sprawdzający, czy każdy indeks `[1]` istnieje i należy do uprawnień pytającego.
  - Ewaluacja: `Recall@5 >= 0,90`, `Faithfulness` kalibrowane *Cohen's kappa >= 0,75* + 100% zielonych testów bezpieczeństwa RBAC w CI.

### Case 3: Agent wspierający zespół inżynierów (MCP + Sandboxing + HITL)

```mermaid
flowchart LR
    Dev["Inżynier"] --> Agent["Orkiestrator LangGraph (Checkpoint Postgres)"]
    Agent --> MCP["Serwer MCP (Git, Jira, Logi — READ_ONLY)"]
    Agent --> Sand["Sandbox bez sieci (python -I / kontener)"]
    Agent --> HITL["interrupt() HITL (PR merge / deploy / rollback)"]
    HITL --> Audit["OTel / Langfuse Audit Trail"]
```

- **Kluczowe ADR:** wszystkie narzędzia diagnostyczne wystawione przez **MCP** mają uprawnienia `READ_ONLY`; uruchamianie wygenerowanych testów odbywa się w efemerycznym kontenerze bez dostępu do sieci wewnętrznej i bez sekretów produkcyjnych (`env={}`); każda operacja `WRITE`/`DESTRUCTIVE` (np. otwarcie PR z migracją bazy albo rollback) zatrzymuje graf przez `interrupt()` i wymaga jawnego zatwierdzenia inżyniera (*Least Privilege* + *HITL*).

### Case 4: Głosowy agent call-center w czasie rzeczywistym (< 800 ms, *barge-in*, eskalacja)

- **Budżet latencji:** Silero VAD (180 ms) + streaming STT (120 ms) + szybki LLM do 1. zdania przez `buforuj_zdania` (280 ms) + streaming TTS pierwsza klatka (120 ms) + sieć RTT (40 ms) = **740 ms < 800 ms SLO**.
- **Kluczowe ADR:** wybieramy architekturę kaskadową nad WebSocket/WebRTC, żeby wpiąć `PIIVault` (PESEL pacjenta/klienta) między STT a LLM i zapisywać audytowalną transkrypcję; zdarzenie `barge_in` z VAD natychmiast wywołuje `task.cancel()` na generacji i TTS; po 2 nieudanych próbach zrozumienia intencji lub wykryciu wysokiej frustracji agent wywołuje narzędzie `eskaluj_do_konsultanta` i przekazuje żywemu pracownikowi 3-punktowe streszczenie rozmowy.

## 3. Kalkulatory back-of-the-envelope w Pythonie

Poniższy moduł [capacity_planner.py](code/01-kalkulatory-system-design/capacity_planner.py) oraz jego testy [test_capacity_planner.py](code/01-kalkulatory-system-design/test_capacity_planner.py) pozwalają błyskawicznie przeliczać scenariusze Case 1, Case 2/GPU oraz Case 4.

```python
# plik: 01-kalkulatory-system-design/capacity_planner.py
"""Kalkulatory na rozmowy LLM System Design: QPS, FinOps, GPU HA (N+1) i Voice SLO."""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class RaportCase100k:
    srednie_qps: float
    szczytowe_qps: float
    koszt_bez_optymalizacji_mies_usd: float
    koszt_z_routingiem_mies_usd: float
    oszczednosc_procent: float


def policz_system_100k_zgloszen(
    *,
    zgloszen_dziennie: int = 100_000,
    mnoznik_szczytu: float = 3.0,
    cache_hit_rate: float = 0.30,
    udzial_taniego_modelu: float = 0.80,
    koszt_1_frontier_usd: float = 0.008,
    koszt_1_tani_usd: float = 0.0005,
    udzial_batch_api: float = 0.40,
) -> RaportCase100k:
    """Liczy QPS i miesięczny rachunek dla 100k zgłoszeń/dzień (Cache + Routing + Batch API)."""
    sr_qps = zgloszen_dziennie / 86_400.0
    peak_qps = sr_qps * mnoznik_szczytu

    mies_bez_opt = zgloszen_dziennie * 30 * koszt_1_frontier_usd

    # Ruch przepuszczony po Semantic Cache
    do_llm = zgloszen_dziennie * 30 * (1.0 - cache_hit_rate)
    sr_koszt_po_routingu = (
        udzial_taniego_modelu * koszt_1_tani_usd
        + (1.0 - udzial_taniego_modelu) * koszt_1_frontier_usd
    )
    # Batch API daje 50% rabatu na część asynchroniczną (udzial_batch_api)
    mnoznik_batch = (1.0 - udzial_batch_api) * 1.0 + udzial_batch_api * 0.5
    mies_z_opt = do_llm * sr_koszt_po_routingu * mnoznik_batch

    oszczednosc_pct = ((mies_bez_opt - mies_z_opt) / mies_bez_opt) * 100.0
    return RaportCase100k(
        srednie_qps=round(sr_qps, 2),
        szczytowe_qps=round(peak_qps, 2),
        koszt_bez_optymalizacji_mies_usd=round(mies_bez_opt, 2),
        koszt_z_routingiem_mies_usd=round(mies_z_opt, 2),
        oszczednosc_procent=round(oszczednosc_pct, 1),
    )


def policz_liczbe_gpu_ha(
    *,
    szczytowe_qps: float,
    sr_tokenow_out: int,
    wydajnosc_1_gpu_tok_s: float,
    zapas_utylizacji: float = 0.70,
) -> int:
    """Wylicza liczbę kart GPU z zapasem obciążenia (70%) i redundancją N+1 (High Availability)."""
    if wydajnosc_1_gpu_tok_s <= 0 or not (0.1 <= zapas_utylizacji <= 1.0):
        raise ValueError("Niepoprawne parametry wydajności lub utylizacji GPU.")
    wymagane_tok_s = szczytowe_qps * sr_tokenow_out
    efektywne_tok_s_na_gpu = wydajnosc_1_gpu_tok_s * zapas_utylizacji
    podstawowe = math.ceil(wymagane_tok_s / efektywne_tok_s_na_gpu)
    return max(1, podstawowe) + 1  # +1 karta dla redundancji N+1


def sprawdz_budzet_latencji_voice(
    *,
    vad_ms: float,
    stt_ms: float,
    llm_pierwsze_zdanie_ms: float,
    tts_pierwsza_klatka_ms: float,
    siec_rtt_ms: float = 40.0,
    slo_ms: float = 800.0,
) -> tuple[bool, float]:
    """Sprawdza, czy kaskada głosowa mieści się w budżecie czasu rzeczywistego (< 800 ms)."""
    lacznie = round(
        vad_ms + stt_ms + llm_pierwsze_zdanie_ms + tts_pierwsza_klatka_ms + siec_rtt_ms,
        1,
    )
    return lacznie <= slo_ms, lacznie
```

```python
# plik: 01-kalkulatory-system-design/test_capacity_planner.py
"""Testy kalkulatorów przepustowości, FinOps, pojemności GPU (N+1) oraz latencji Voice SLO."""

from __future__ import annotations

from capacity_planner import (
    policz_liczbe_gpu_ha,
    policz_system_100k_zgloszen,
    sprawdz_budzet_latencji_voice,
)


def test_case_100k_zgloszen_obcina_koszt_o_ponad_80_procent() -> None:
    raport = policz_system_100k_zgloszen()
    assert raport.srednie_qps == 1.16
    assert raport.szczytowe_qps == 3.47
    assert raport.koszt_bez_optymalizacji_mies_usd == 24_000.0
    assert raport.koszt_z_routingiem_mies_usd < 4_000.0
    assert raport.oszczednosc_procent > 85.0


def test_pojemnosc_gpu_zawsze_uwzglednia_redundancje_n_plus_1() -> None:
    # 5 QPS * 200 tok = 1000 tok/s; 1 GPU przy 70% z 800 tok/s = 560 tok/s -> ceil(1000/560) = 2
    # Z redundancją N+1 -> 3 karty GPU
    assert policz_liczbe_gpu_ha(
        szczytowe_qps=5.0, sr_tokenow_out=200, wydajnosc_1_gpu_tok_s=800.0
    ) == 3


def test_budzet_latencji_voice_weryfikuje_slo_800ms() -> None:
    ok, ms = sprawdz_budzet_latencji_voice(
        vad_ms=180.0,
        stt_ms=120.0,
        llm_pierwsze_zdanie_ms=280.0,
        tts_pierwsza_klatka_ms=120.0,
        siec_rtt_ms=40.0,
    )
    assert ok is True
    assert ms == 740.0

    ok_wolny, ms_wolny = sprawdz_budzet_latencji_voice(
        vad_ms=300.0,
        stt_ms=200.0,
        llm_pierwsze_zdanie_ms=500.0,
        tts_pierwsza_klatka_ms=200.0,
    )
    assert ok_wolny is False
    assert ms_wolny > 800.0
```

## Ćwiczenia

1. **Symulacja Black Friday:** W Case 1 `mnoznik_szczytu` skacze w Black Friday z `3.0` na `12.0` (`~13,9` QPS). Użyj `policz_liczbe_gpu_ha`, aby policzyć ile kart GPU (po `800 tok/s`, `250 tok` odpowiedzi) potrzebowałbyś na własnym `vLLM` oraz wyjaśnij, dlaczego w tej sytuacji lepsza jest architektura hybrydowa (`vLLM` na bazowy ruch + *spillover* na komercyjne API).
2. **Własny ADR dla Case 2:** W prawniczym RAG pojawia się nowa wersja regulaminu pracy, która nadpisuje poprzednią z 2024 roku. Jak zaprojektujesz schemat metadanych i reindeksację, żeby model nigdy nie zacytował starej, nieaktualnej wersji?

<details><summary>Rozwiązania referencyjne</summary>

1. `13,9 × 250 = 3475 tok/s`; przy 70% utylizacji z 800 tok/s (`560 tok/s` na kartę) daje `ceil(3475 / 560) = 7` + 1 HA = **8 kart GPU**. Płacenie za 8 kart przez cały rok dla 3 dni szczytu jest nieopłacalne — dlatego trzymasz 2–3 karty `vLLM` pod ruch bazowy, a nadwyżkę powyżej 80% utylizacji przekierowujesz (*burst spillover*) na komercyjne API.
2. Każdy dokument ma pola `status: Literal["active", "superseded"]`, `effective_from` i `content_sha256`. Wgranie nowej wersji atomowo zmienia status starego dokumentu na `"superseded"` w bazie wektorowej, a pre-filtr w RAG zawsze wymusza warunek `status == "active"` (chyba że użytkownik jawnie zapyta o wersję historyczną z konkretnej daty).

</details>

## Ściągawka

| Case Study | Główne wąskie gardło | Kluczowa decyzja ADR |
| :--- | :--- | :--- |
| 100k zgłoszeń/dzień | Koszt (\$24k/mies.) | Semantic Cache + Routing 80/20 + Batch API (-86%) |
| 5k pracowników RAG | Wyciek RBAC / ZDR | Pre-filtering ACL + PII Vault + UE endpoint + cytowania |
| Agent inżynierski | Excessive Agency | MCP `READ_ONLY` + sandbox bez sieci + `interrupt()` HITL |
| Voice call-center | Latencja > 800 ms | Kaskada streaming + `buforuj_zdania` + `barge_in` |

## Podsumowanie

1. Każde zadanie *LLM System Design* zaczynaj od 4 liczb (wolumen, latencja SLO, budżet, prywatność) i szybkiego rachunku QPS/kosztów zanim narysujesz architekturę.
2. Zawsze wybieraj najprostszy wzorzec wystarczający do problemu i planuj redundancję `N+1` przy własnych GPU oraz Evals/bezpieczeństwo od dnia pierwszego.

---

**Poprzednia lekcja:** [Moduł 17, Lekcja 1: Architektura v2, ADR-y i wdrożenie Enterprise AI Copilots Platform](../17-projekt-flagowy-enterprise-copilot/01-architektura-adr-i-wdrozenie-enterprise-copilot.md) · **Następna lekcja:** [2. Najczęstsze pytania techniczne, pułapki rekrutacyjne, Applied AI Discovery i obrona portfolio](02-pytania-rekrutacyjne-pulapki-i-obrona-portfolio.md) · [Spis treści modułu](README.md) · [Spis treści serii](../README.md)
