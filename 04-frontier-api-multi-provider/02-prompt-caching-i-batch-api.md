---
id: llm-eng-04-02
title: Ekonomia tokenów w praktyce — Prompt Caching i Batch API
difficulty: Średni
section: Część II — Rdzeń LLM Engineeringu: API Frontier, Kontekst i Dane Strukturalne
prerequisites:
  - 01-trzy-frontier-sdk-i-multi-provider-routing.md
---

# 2. Ekonomia tokenów w praktyce: Prompt Caching i Batch API

## Informacje o module

- **Poziom trudności:** Średni.
- **Wymagania wstępne:** [Lekcja 1: Trzy oficjalne SDK i Multi-Provider Routing](01-trzy-frontier-sdk-i-multi-provider-routing.md). Nie musisz znać wewnętrznej implementacji jąder CUDA — wyjaśniamy mechanizm KV Cache na czystym poziomie inżynierskim.
- **Cele nauki:** Po tej lekcji potrafisz:
  1. Wyjaśnić, jak działa **Prompt Caching** na poziomie KV Cache po stronie dostawcy API, dlaczego prefiks musi być identyczny co do bajtu i jakie różnice cenowe występują między Anthropic, OpenAI i Google Gemini.
  2. Zbudować automatyczny detektor pułapek unieważniających cache (znaczniki czasu, UUID, `user_id` na górze promptu) oraz policzyć pełny zwrot inwestycji z uwzględnieniem 25% dopłaty za zapis cache (`cache_write`).
  3. Zdecydować, kiedy przenieść obciążenie na **Batch API** (50% rabatu w zamian za okno SLA 24h), wygenerować poprawny plik JSONL z unikalnymi `custom_id` i bezpiecznie sparsować częściowe błędy w wynikach.

---

Kiedy prototyp aplikacji LLM trafia na produkcję z ruchem rzędu 10 000 zapytań dziennie, pierwsza faktura z API potrafi wywołać szok u zarządu. W dziewięciu na dziesięć przypadków nie jest to wina „zbyt drogiego modelu”, lecz marnotrawstwa dwóch rodzajów: wielokrotnego płacenia za przeliczanie dokładnie tego samego, 8-tysięcznotokenowego prefiksu (instrukcje systemowe, definicje 20 narzędzi, baza przykładów *few-shot*) oraz przetwarzania w drogim trybie synchronicznym zadań, które równie dobrze mogłyby poczekać do rana (nocna klasyfikacja faktur, generowanie opisów produktów, uruchamianie dużych ewaluacji).

W tej lekcji rozłożymy na czynniki pierwsze dwa narzędzia, które bez utraty jakości odpowiedzi potrafią obciąć rachunek za API LLM o **50% do 85%**: **Prompt Caching** oraz **Batch API**. Każdą tezę policzymy na prawdziwych liczbach i zabezpieczymy automatycznymi testami w `code/02-caching-i-batch/`.

## 1. Jak działa Prompt Caching pod spodem i różnice u trzech dostawców

Aby zrozumieć, dlaczego Prompt Caching działa wyłącznie dla **prefiksu** i psuje się po zmianie jednego bajtu na początku promptu, musisz spojrzeć na fazę *prefill* w architekturze Transformera. Kiedy wysyłasz do modelu 8 000 tokenów wejściowych, silnik na GPU dostawcy oblicza dla każdej warstwy wektory kluczy i wartości uwagi (**KV Cache**, ang. *Key–Value Cache*). Ze względu na przyczynową maskę uwagi (*causal attention*) stan KV tokenu numer $t$ zależy wyłącznie od tokenów $1, 2, \dots, t$ — **nigdy** od tokenów stojących dalej.

Oznacza to prostą własność matematyczną: jeśli dwa kolejne zapytania mają **identyczny co do bajtu początek** (np. pierwsze 8 000 tokenów to definicje narzędzi, regulamin firmy i przykłady), to ich macierze KV dla pierwszych 8 000 tokenów są matematycznie identyczne! Zamiast przeliczać miliardy operacji macierzowych od zera, serwer dostawcy zachowuje gotowy KV Cache prefiksu w pamięci GPU/HBM (albo szybkiej pamięci NVMe/RAM hosta) pod skrótem kryptograficznym prefiksu przez określone okno czasu życia (**TTL**, zwykle 5 minut, odświeżane przy każdym trafieniu, albo 1 godzina przy rozszerzonym TTL). Kolejne zapytanie natychmiast wczytuje gotowy stan i liczy *prefill* wyłącznie dla ostatnich 500 dynamicznych tokenów pytania użytkownika — obniżając zarówno rachunek, jak i czas do pierwszego tokenu (*TTFT*) nawet o 50–80%.

Oto jak ten sam mechanizm jest wystawiony w API wszystkich trzech dostawców:
- **Anthropic Claude (`cache_control: {"type": "ephemeral"}`):** jawne punkty kontrolne (*breakpoints*) w blokach `system`, `tools` i `messages`. Wymaga minimalnej długości prefiksu (1 024 tokeny dla Sonnet/Opus, 2 048 dla mniejszych wariantów). Odczyt z cache kosztuje **10% stawki podstawowej** (90% rabatu, np. \$0,30 zamiast \$3,00 / 1M), natomiast **pierwszy zapis do cache kosztuje 125% stawki podstawowej** (25% dopłaty, \$3,75 / 1M)!
- **OpenAI (Automatic Prompt Caching):** działa w pełni automatycznie dla prefiksów $\ge 1024$ tokenów (co 128 tokenów). Odczyt daje 50–90% rabatu (zależnie od modelu, np. \$0,50 zamiast \$2,00 / 1M dla `gpt-4.1`), bez dopłaty za zapis. Dla rozproszonego ruchu z wieloma najemcami można przekazać opcjonalny `prompt_cache_key`, żeby kierować podobne prefiksy na tę samą maszynę routingu.
- **Google Gemini (Implicit vs Explicit Caching):** nowsze modele Gemini oferują automatyczny *implicit caching* (podobnie do OpenAI) oraz jawny *explicit caching* (`client.caches.create(...)` → `cached_content=...`), przydatny przy ogromnych statycznych korpusach (np. cały 200-stronicowy podręcznik trzymany przez godzinę z osobną opłatą za przechowywanie w czasie).

```mermaid
flowchart TD
    subgraph "DOBRZE: Stały prefiks na górze"
        G1["1. Stałe definicje narzędzi + instrukcje (8000 tok) -> CACHE HIT 90% taniej"] --> G2["2. Dynamiczne: czas, user_id, pytanie (500 tok) -> pełna stawka"]
    end
    subgraph "ŹLE: Dynamiczna data w 1. linii"
        B1["1. Current time: 13:42:11 (8 tok) -> ZMIENIA HASH PREFIKSU!"] --> B2["2. Instrukcje (8000 tok) -> 100% CACHE MISS (+25% dopłaty zapisu!)"]
    end
```

## 2. Policzona ekonomia Prompt Caching i kiedy NIE wolno go włączać

Właśnie ta 25% dopłata za zapis w Anthropic sprawia, że bezmyślne włączenie `cache_control` na każdym żądaniu potrafi **podnieść** koszty zamiast je obniżyć! Sprawdźmy oba scenariusze na liczbach z naszego kalkulatora `caching_i_batch.py` (stawki Claude Sonnet: \$3,00 wejście, \$3,75 zapis cache, \$0,30 odczyt cache, \$15,00 wyjście):

1. **Scenariusz produkcyjny (10 000 zapytań/dzień, stały prefiks 8 000 tok, 500 tok pytania, 400 tok odpowiedzi, 90% trafień w cache):**
   - **Bez Prompt Caching:** 300 000 zapytań miesięcznie × (8 500 tok × \$3 + 400 tok × \$15) / $10^6$ = **\$9 450,00 / miesiąc**.
   - **Z Prompt Caching (90% hit / 10% miss z dopłatą 25%):** **\$3 798,00 / miesiąc**.
   - **Miesięczna oszczędność:** **\$5 652,00 (59,8% całego rachunku)** — z jednej decyzji architektonicznej o kolejności bloków w prompcie!
2. **Scenariusz pułapki (0% trafień — np. 100 zapytań dziennie z losowym `Current time:` w 1. linii promptu lub odstępy między zapytaniami dłuższe niż 5-minutowe TTL):**
   - Bez cache: **\$82,80 / miesiąc**.
   - Z włączonym `cache_control` przy 0% trafień: płacisz \$3,75 zamiast \$3,00 za każde żądanie, co podbija rachunek do **\$100,80 / miesiąc** (+21,7% straty!).

Dlatego zasada inżynierska brzmi: **wszystkie dane zmienne per żądanie (`Current time`, `user_id`, pobrane dokumenty RAG konkretnego użytkownika) ZAWSZE umieszczaj na końcu promptu, nigdy w prefiksie systemowym** — a w testach CI uruchamiaj automatyczny strażnik (`sprawdz_prefiks_pod_prompt_cache`), który zablokuje PR, jeśli ktoś wklei znacznik czasu albo UUID do szablonu prefiksu. A kiedy **nie** włączać jawnego `cache_control` (Anthropic)? Gdy ruch jest rzadszy niż 1 zapytanie na okno TTL (np. pojedyncze żądanie raz na 20 minut) albo prefiks jest krótszy niż próg 1 024 tokenów.

## 3. Batch API: 50% taniej w zamian za okno 24h

Prompt Caching tnie koszty wyłącznie wtedy, gdy zapytania dzielą wspólny prefiks. Co jednak z zadaniami masowymi, w których każdy z 50 000 dokumentów jest zupełnie inny (np. ekstrakcja danych z archiwalnych faktur, generowanie zapytań testowych do ewaluacji, nocne streszczanie zgłoszeń albo destylacja zbioru treningowego z Modułu 13)?

Wszyscy trzej dostawcy Frontier (OpenAI Batch API, Anthropic Message Batches, Google Gemini Batch) oferują **asynchroniczne Batch API z 50% rabatem na tokeny wejściowe i wyjściowe** w zamian za brak gwarancji natychmiastowej odpowiedzi (okno SLA do 24 godzin, w praktyce zwykle 15 minut do kilku godzin) oraz znacznie wyższe limity przepustowości (nie zużywasz swojej synchronicznej puli RPM/TPM dla ruchu na żywo!).

Policzmy: przetworzenie 50 000 faktur po 2 000 tokenów wejścia i 300 tokenów wyjścia na modelu za \$2 / \$8 (np. `gpt-4.1`) kosztuje:
- Synchronicznie: $50\thinspace 000 \times (\frac{2000}{10^6}\times 2 + \frac{300}{10^6}\times 8) = 50\thinspace 000 \times 0{,}0064 = \mathbf{320\text{ USD}}$.
- Przez **Batch API (50% rabatu)**: **\$160** (i zero błędów `429` w aplikacji dla użytkowników dziennych).

Jak to działa technicznie? Zamiast wysyłać 50 000 pojedynczych zapytań HTTP, zapisujesz je lokalnie do pliku **JSONL**, gdzie każda linia ma unikalny identyfikator **`custom_id`**, metodę `POST`, ścieżkę `/v1/chat/completions` oraz pełne ciało `body`, wgrywasz plik przez `client.files.create(..., purpose="batch")` i zakładasz zadanie `client.batches.create(...)`. Po zakończeniu pobierasz plik wyjściowy JSONL i dopasowujesz odpowiedzi po `custom_id` — pamiętając o dwóch obowiązkowych strażnikach:
1. **Unikalność `custom_id`:** duplikat ID w pliku wejściowym powoduje odrzucenie całego batcha po stronie API albo nadpisanie wyników przy parsowaniu.
2. **Obsługa częściowych błędów:** w batchu 50 000 rekordów może się zdarzyć, że 49 980 zakończyło się statusem `200`, a 20 pojedynczych rekordów zwróciło błąd (np. przekroczony kontekst lub chwilowy błąd po stronie dostawcy). Parser musi rozdzielić wynik na słownik `sukcesy` i słownik `bledy`, żebyś mógł ponowić wyłącznie te 20 brakujących pozycji.

Kiedy **nie** używać Batch API? W każdej interakcji synchronicznej (czat użytkownika, narzędzia agenta w pętli, autouzupełnianie) oraz tam, gdzie wynik musi być dostępny w sekundach lub minutach (SLA Batch API wynosi 24 godziny i nie daje gwarancji krótszego czasu).

## 4. Kompletny kod, weryfikacja i test mutacyjny

Poniżej znajdują się pełne pliki z katalogu `code/02-caching-i-batch/`.

```toml
# plik: 02-caching-i-batch/pyproject.toml
[project]
name = "m04-caching-i-batch"
version = "0.1.0"
description = "Moduł 4, Lekcja 2: Prompt Caching, ekonomia tokenów i generator zadań Batch API."
requires-python = ">=3.12"
dependencies = [
    "pydantic>=2.10.0",
]

[dependency-groups]
dev = [
    "mypy>=1.14.0",
    "pytest>=8.3.0",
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
```

```python
# plik: 02-caching-i-batch/caching_i_batch.py
"""Analizator stabilności Prompt Cache oraz generator i parser zadań Batch API (JSONL)."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

_WZORCE_ZABIAJACE_CACHE: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("znacznik_czasu_iso", re.compile(r"\b\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2})?\b")),
    (
        "uuid",
        re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I),
    ),
    ("id_sesji_lub_uzytkownika", re.compile(r"\b(?:user_id|session_id|request_id)\s*[:=]", re.I)),
)


@dataclass(frozen=True, slots=True)
class RaportStabilnosciCache:
    stabilny: bool
    szacowane_tokeny_prefiksu: int
    spelnia_prog_1024: bool
    wykryte_zagrozenia: list[str]


def sprawdz_prefiks_pod_prompt_cache(prefiks_systemowy: str) -> RaportStabilnosciCache:
    """Wykrywa wzorce unieważniające KV Cache (timestamp, UUID, user_id) w prefiksie."""
    zagrozenia: list[str] = []
    for nazwa, wzorzec in _WZORCE_ZABIAJACE_CACHE:
        if wzorzec.search(prefiks_systemowy):
            zagrozenia.append(nazwa)

    # Konserwatywna estymacja dla języka polskiego/kodu: ~3.5 znaku na token
    szacowane_tokeny = int(len(prefiks_systemowy) / 3.5)
    return RaportStabilnosciCache(
        stabilny=len(zagrozenia) == 0,
        szacowane_tokeny_prefiksu=szacowane_tokeny,
        spelnia_prog_1024=szacowane_tokeny >= 1024,
        wykryte_zagrozenia=zagrozenia,
    )


@dataclass(frozen=True, slots=True)
class PorownanieKosztowCache:
    koszt_bez_cache_usd: float
    koszt_z_cache_usd: float
    oszczednosc_usd: float
    oszczednosc_procent: float


def policz_ekonomie_prompt_cache(
    *,
    zapytania_dziennie: int,
    tokeny_prefiksu: int,
    tokeny_dynamiczne_wejscia: int,
    tokeny_wyjscia: int,
    wspolczynnik_trafien_cache: float,
    cena_wejscie_1m: float = 3.00,
    cena_cache_zapis_1m: float = 3.75,
    cena_cache_odczyt_1m: float = 0.30,
    cena_wyjscie_1m: float = 15.00,
) -> PorownanieKosztowCache:
    """Porównuje koszt miesięczny (30 dni) bez Prompt Caching vs z Prompt Caching."""
    if not 0.0 <= wspolczynnik_trafien_cache <= 1.0:
        raise ValueError("Współczynnik trafień cache musi mieścić się w [0.0, 1.0].")

    laczne_zapytania = zapytania_dziennie * 30
    wejscie_lacznie = tokeny_prefiksu + tokeny_dynamiczne_wejscia

    bez_cache = laczne_zapytania * (
        (wejscie_lacznie / 1_000_000) * cena_wejscie_1m
        + (tokeny_wyjscia / 1_000_000) * cena_wyjscie_1m
    )

    zapytania_hit = laczne_zapytania * wspolczynnik_trafien_cache
    zapytania_miss = laczne_zapytania * (1.0 - wspolczynnik_trafien_cache)

    z_cache = (
        zapytania_hit * (tokeny_prefiksu / 1_000_000) * cena_cache_odczyt_1m
        + zapytania_miss * (tokeny_prefiksu / 1_000_000) * cena_cache_zapis_1m
        + laczne_zapytania * (tokeny_dynamiczne_wejscia / 1_000_000) * cena_wejscie_1m
        + laczne_zapytania * (tokeny_wyjscia / 1_000_000) * cena_wyjscie_1m
    )

    oszczednosc = bez_cache - z_cache
    procent = (oszczednosc / bez_cache) * 100.0 if bez_cache > 0 else 0.0
    return PorownanieKosztowCache(
        koszt_bez_cache_usd=round(bez_cache, 2),
        koszt_z_cache_usd=round(z_cache, 2),
        oszczednosc_usd=round(oszczednosc, 2),
        oszczednosc_procent=round(procent, 1),
    )


class ZadanieBatch(BaseModel):
    model_config = ConfigDict(frozen=True)

    custom_id: str = Field(min_length=1, max_length=64)
    system_prompt: str = Field(min_length=1)
    user_prompt: str = Field(min_length=1)
    model: str = "gpt-4.1"
    max_tokens: int = Field(default=512, ge=1)


def zapisz_plik_batch_openai_jsonl(zadania: list[ZadanieBatch], sciezka: Path) -> int:
    """Generuje poprawny plik wejściowy JSONL dla OpenAI Batch API (50% taniej, 24h SLA)."""
    if not zadania:
        raise ValueError("Lista zadań Batch API nie może być pusta.")
    ids = [z.custom_id for z in zadania]
    if len(ids) != len(set(ids)):
        raise ValueError("Identyfikatory custom_id w pliku Batch API muszą być unikalne.")

    sciezka.parent.mkdir(parents=True, exist_ok=True)
    with sciezka.open("w", encoding="utf-8") as plik:
        for z in zadania:
            wiersz = {
                "custom_id": z.custom_id,
                "method": "POST",
                "url": "/v1/chat/completions",
                "body": {
                    "model": z.model,
                    "temperature": 0.0,
                    "max_tokens": z.max_tokens,
                    "messages": [
                        {"role": "system", "content": z.system_prompt},
                        {"role": "user", "content": z.user_prompt},
                    ],
                },
            }
            plik.write(json.dumps(wiersz, ensure_ascii=False) + "\n")
    return len(zadania)


def parsuj_wyniki_batch_jsonl(sciezka: Path) -> tuple[dict[str, str], dict[str, str]]:
    """Rozdziela wyjściowy plik JSONL Batch API na słownik sukcesów i słownik błędów."""
    sukcesy: dict[str, str] = {}
    bledy: dict[str, str] = {}
    with sciezka.open("r", encoding="utf-8") as plik:
        for linia in plik:
            oczyszczona = linia.strip()
            if not oczyszczona:
                continue
            rekord = json.loads(oczyszczona)
            cid = str(rekord["custom_id"])
            if rekord.get("error") is not None:
                bledy[cid] = str(rekord["error"])
                continue
            odp = rekord.get("response") or {}
            if odp.get("status_code") != 200:
                bledy[cid] = f"HTTP {odp.get('status_code')}"
                continue
            tresc = odp["body"]["choices"][0]["message"]["content"]
            sukcesy[cid] = str(tresc)
    return sukcesy, bledy


if __name__ == "__main__":
    raport = policz_ekonomie_prompt_cache(
        zapytania_dziennie=10_000,
        tokeny_prefiksu=8_000,
        tokeny_dynamiczne_wejscia=500,
        tokeny_wyjscia=400,
        wspolczynnik_trafien_cache=0.90,
    )
    print(f"Koszt miesięczny bez cache: ${raport.koszt_bez_cache_usd:,.2f}")
    print(f"Koszt miesięczny z cache:   ${raport.koszt_z_cache_usd:,.2f}")
    print(
        f"Oszczędność:                ${raport.oszczednosc_usd:,.2f} "
        f"({raport.oszczednosc_procent}%)"
    )
```

```python
# plik: 02-caching-i-batch/test_caching_i_batch.py
"""Testy detektora stabilności Prompt Cache, kalkulatora ekonomii i Batch API JSONL."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from caching_i_batch import (
    ZadanieBatch,
    parsuj_wyniki_batch_jsonl,
    policz_ekonomie_prompt_cache,
    sprawdz_prefiks_pod_prompt_cache,
    zapisz_plik_batch_openai_jsonl,
)


def test_wykrywa_timestamp_i_user_id_uniewazniajace_cache() -> None:
    zepsuty_prefiks = (
        "Current time: 2026-12-29 13:42:11\n"
        "user_id: usr_42\n"
        + ("Stały regulamin firmy. " * 250)
    )
    raport = sprawdz_prefiks_pod_prompt_cache(zepsuty_prefiks)
    assert raport.stabilny is False
    assert "znacznik_czasu_iso" in raport.wykryte_zagrozenia
    assert "id_sesji_lub_uzytkownika" in raport.wykryte_zagrozenia
    assert raport.spelnia_prog_1024 is True


def test_czysty_prefiks_przechodzi_walidacje_cache() -> None:
    czysty_prefiks = "Zasady klasyfikacji zgłoszeń B2B. " * 150
    raport = sprawdz_prefiks_pod_prompt_cache(czysty_prefiks)
    assert raport.stabilny is True
    assert raport.wykryte_zagrozenia == []
    assert raport.spelnia_prog_1024 is True


def test_ekonomia_prompt_cache_uwzglednia_doplate_za_zapis_cache() -> None:
    # 0% trafień (100% miss -> płacimy stawkę zapisu 3.75 zamiast 3.00 -> drożej niż bez cache!)
    sam_zapis = policz_ekonomie_prompt_cache(
        zapytania_dziennie=100,
        tokeny_prefiksu=8_000,
        tokeny_dynamiczne_wejscia=200,
        tokeny_wyjscia=200,
        wspolczynnik_trafien_cache=0.0,
    )
    assert sam_zapis.koszt_z_cache_usd > sam_zapis.koszt_bez_cache_usd

    # 90% trafień przy 10k zapytań/dzień -> oszczędność przekracza $5000/miesiąc
    wysokie_trafienia = policz_ekonomie_prompt_cache(
        zapytania_dziennie=10_000,
        tokeny_prefiksu=8_000,
        tokeny_dynamiczne_wejscia=500,
        tokeny_wyjscia=400,
        wspolczynnik_trafien_cache=0.90,
    )
    assert wysokie_trafienia.oszczednosc_usd > 5_000.0
    assert wysokie_trafienia.oszczednosc_procent > 55.0


def test_batch_api_zapis_odrzuca_duplikaty_i_parsuje_czesciowe_bledy(tmp_path: Path) -> None:
    wejscie = tmp_path / "batch_in.jsonl"
    with pytest.raises(ValueError, match="unikalne"):
        zapisz_plik_batch_openai_jsonl(
            [
                ZadanieBatch(custom_id="req-1", system_prompt="sys", user_prompt="a"),
                ZadanieBatch(custom_id="req-1", system_prompt="sys", user_prompt="b"),
            ],
            wejscie,
        )

    liczba = zapisz_plik_batch_openai_jsonl(
        [
            ZadanieBatch(custom_id="req-1", system_prompt="sys", user_prompt="Faktura 1"),
            ZadanieBatch(custom_id="req-2", system_prompt="sys", user_prompt="Faktura 2"),
        ],
        wejscie,
    )
    assert liczba == 2
    pierwszy = json.loads(wejscie.read_text(encoding="utf-8").splitlines()[0])
    assert pierwszy["url"] == "/v1/chat/completions"

    wyjscie = tmp_path / "batch_out.jsonl"
    wyjscie.write_text(
        json.dumps(
            {
                "custom_id": "req-1",
                "error": None,
                "response": {
                    "status_code": 200,
                    "body": {"choices": [{"message": {"content": "OK-1"}}]},
                },
            }
        )
        + "\n"
        + json.dumps({"custom_id": "req-2", "error": {"code": "rate_limit"}, "response": None})
        + "\n",
        encoding="utf-8",
    )

    sukcesy, bledy = parsuj_wyniki_batch_jsonl(wyjscie)
    assert sukcesy == {"req-1": "OK-1"}
    assert "req-2" in bledy
```

Uruchomienie weryfikacji i kalkulatora w `04-frontier-api-multi-provider/code/02-caching-i-batch`:

```bash
cd 04-frontier-api-multi-provider/code/02-caching-i-batch
uv sync
uv run ruff check .
uv run mypy .
uv run pytest -v
uv run python caching_i_batch.py
```

Prawdziwe wyjście kalkulatora:

```text
Koszt miesięczny bez cache: $9,450.00
Koszt miesięczny z cache:   $3,798.00
Oszczędność:                $5,652.00 (59.8%)
```

W **teście mutacyjnym** zamieniliśmy mnożenie `* cena_cache_zapis_1m` na `* cena_wejscie_1m` (ignorując 25% dopłatę za zapis cache w Anthropic). Test `test_ekonomia_prompt_cache_uwzglednia_doplate_za_zapis_cache` natychmiast padł (`assert 82.8 > 82.8`), zabijając mutację.

> [!NOTE] [TODO: LIVE-API]
> Pomiar na żywo faktycznego trafienia w Prompt Cache (dwa kolejne wywołania z prefiksem > 1 500 tokenów i weryfikacja `cache_creation_input_tokens` → `cache_read_input_tokens` na Anthropic oraz `cached_tokens` na OpenAI) został odroczony do Fazy 2 jako pozycja **`API-04-02`** w [TODO_LIVE_API.md](../TODO_LIVE_API.md) (szacowany koszt: ok. \$0,03).

## Ćwiczenia

1. **Punkt opłacalności (*break-even*) dla Anthropic Prompt Cache:** Przy dopłacie +25% za zapis i rabacie -90% za odczyt policz analitycznie (a potem sprawdź w `policz_ekonomie_prompt_cache`), jaki minimalny współczynnik trafień (`wspolczynnik_trafien_cache`) sprawia, że Prompt Caching zaczyna się opłacać względem stawki bazowej.
2. **Łączenie Prompt Caching z Batch API:** Anthropic pozwala łączyć oba mechanizmy naraz (50% rabat Batch API + rabat Prompt Cache, jeśli posortujesz zadania w pliku JSONL według wspólnego prefiksu!). Wyjaśnij, dlaczego kolejność wierszy w pliku JSONL ma znaczenie dla trafień cache podczas przetwarzania wsadowego.
3. **Walidacja limitu rozmiaru pliku Batch API:** OpenAI Batch API ogranicza pojedynczy plik JSONL do 50 000 zapytań i 200 MB. Dopisz do `zapisz_plik_batch_openai_jsonl` strażnik rzucający `ValueError`, gdy `len(zadania) > 50_000`, oraz funkcję `podziel_na_partie(zadania, max_rozmiar=50_000)` korzystającą z generatora `yield` z Modułu 1.

<details>
<summary>Rozwiązania referencyjne</summary>

1. **Punkt opłacalności (*break-even*):**
   - Niech $h$ to współczynnik trafień (odczyt za $0{,}1\times$ ceny), a $(1 - h)$ to odsetek zapisów (za $1{,}25\times$ ceny).
   - Warunek opłacalności: $0{,}1 h + 1{,}25(1 - h) < 1{,}0 \iff 1{,}25 - 1{,}15 h < 1{,}0 \iff h > \frac{0{,}25}{1{,}15} \approx 0{,}217$ (**21,7%**).
   - Oznacza to, że wystarczy średnio **więcej niż 1 trafienie (odczyt) na każde 4 zapisy** w oknie TTL (czyli już 2 wywołania w ciągu 5 minut — 1 zapis + 1 odczyt dają $h = 0{,}50 > 0{,}217$, czyli `50% > 21,7%`), żeby Prompt Caching wyszedł na plus!

2. **Dlaczego kolejność w pliku JSONL wpływa na cache w Batch API:**
   - Jeśli przetwarzasz dokumenty dla 10 różnych klientów, z których każdy ma inny regulamin (prefiks), i wrzucisz wiersze w losowej kolejności, to kolejne żądania w klastrze GPU dostawcy będą ciągle mijać się z cache. Pogrupowanie wierszy w JSONL według prefiksu (`sort(key=lambda z: z.system_prompt)`) zwiększa prawdopodobieństwo trafień w ten sam rozgrzany blok KV Cache.

3. **Dzielenie dużych partii generatorem:**
   ```python
   def podziel_na_partie(
       zadania: list[ZadanieBatch], max_rozmiar: int = 50_000
   ) -> Iterator[list[ZadanieBatch]]:
       for start in range(0, len(zadania), max_rozmiar):
           yield zadania[start : start + max_rozmiar]
   ```

</details>

## Ściągawka

| Technika | Typowa oszczędność | Warunek konieczny | Kiedy NIE używać |
| :--- | :--- | :--- | :--- |
| **Prompt Caching** | 50–90% na wejściu + szybsze TTFT | Identyczny co do bajtu prefiks $\ge 1024$ tok; ruch w oknie TTL | Rzadkie wywołania (< 1 na 5 min) lub dynamiczny timestamp w 1. linii |
| **Batch API** | 50% na wejściu i wyjściu + wyższe limity | Przetwarzanie offline, akceptowalne SLA do 24h | Czat na żywo, agenty synchroniczne, niski timeout użytkownika |
| **Detektor stabilności w CI** | Chroni przed cichą regresją rachunku | RegEx blokujący daty/UUID/`user_id` w prefiksie | — (warto uruchamiać w każdym projekcie z cache) |

## Podsumowanie

1. Prompt Caching wykorzystuje przyczynową naturę uwagi w Transformerach do ponownego użycia macierzy KV dla stałego prefiksu — na 10 000 zapytań dziennie obniżył w naszym obliczeniu rachunek miesięczny z \$9 450 do \$3 798 (**-59,8%**).
2. Jeden dynamiczny znacznik czasu lub `user_id` wklejony na górze promptu unieważnia cały cache i w Anthropic (przez 25% dopłatę za zapis) potrafi wręcz **podnieść** koszty o 21,7%.
3. Batch API daje gwarantowany 50% rabat dla wszystkich zadań niewymagających odpowiedzi natychmiastowej, pod warunkiem rygorystycznej unikalności `custom_id` i obsługi częściowych błędów w wynikowym JSONL.

---

**Poprzednia lekcja:** [1. Trzy oficjalne SDK (`openai`, `anthropic`, `google-genai`) i Multi-Provider Routing](01-trzy-frontier-sdk-i-multi-provider-routing.md) · **Następny moduł:** [Moduł 5: Context Engineering, modele rozumujące (Reasoning) i niezawodne Structured Outputs](../05-context-engineering-i-structured-outputs/README.md) · [Spis treści modułu](README.md) · [Spis treści serii](../README.md)
