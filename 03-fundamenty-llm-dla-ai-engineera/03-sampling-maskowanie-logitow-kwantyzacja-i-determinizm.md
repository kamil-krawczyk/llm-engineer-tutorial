---
id: llm-eng-03-03
title: Generowanie tekstu, sampling, maskowanie logitów, kwantyzacja i granice determinizmu
difficulty: Podstawowy
section: Część II — Fundamenty LLM i Rdzeń LLM Engineeringu
prerequisites:
  - 02-tokenizacja-attention-kv-cache-i-prefill-decode.md
---

# 3. Generowanie tekstu, sampling, maskowanie logitów, kwantyzacja i granice determinizmu

## Informacje o module

- **Poziom trudności:** Podstawowy.
- **Wymagania wstępne:** [Lekcja 2: Tokenizacja BPE, Attention, KV Cache i Prefill vs Decode](02-tokenizacja-attention-kv-cache-i-prefill-decode.md). Nie potrzebujesz rachunku prawdopodobieństwa poza procentami.
- **Cele nauki:** Po tej lekcji potrafisz:
  1. Zaimplementować w Pythonie pełny potok samplingu (`repeat_penalty`, `softmax` z `temperature`, `top_k`, `top_p`, `min_p`) i świadomie dobierać jego parametry pod ekstrakcję JSON, RAG oraz tekst kreatywny.
  2. Wyjaśnić i zakodować **maskowanie logitów** (*Constrained Decoding*), czyli dokładnie ten mechanizm, który pod spodem gwarantuje 100% poprawności *Structured Outputs* w Module 5.
  3. Udowodnić w `numpy`, jak niełączność arytmetyki `FP16` (w połączeniu z *batchingiem* na GPU i routingiem MoE) łamie determinizm nawet przy `temperature=0` — i dlaczego AI Engineer testuje systemy przez **Evals** zamiast porównywania napisów.
  4. Ocenić wpływ kwantyzacji (`FP16`/`BF16` → `FP8` → `INT4`) na VRAM, liczbę kart GPU, szybkość `tok/s` oraz ryzyko degradacji jakości przy wartościach odstających (*outliers*).

---

Po przejściu tokenów przez wszystkie warstwy Transformera model nie zwraca jeszcze gotowego słowa. Na wyjściu ostatniej warstwy powstaje jeden długi wektor surowych liczb rzeczywistych — po jednej liczbie dla każdego tokenu w słowniku (np. `150 000–200 000` liczb). Te surowe oceny nazywają się **logitami** (ang. *logits*). To, co dzieje się z wektorem logitów w ciągu ułamka milisekundy przed wylosowaniem kolejnego tokenu, decyduje o trzech rzeczach kluczowych dla AI Engineera: czy model wygeneruje spójny tekst czy losowy bełkot, w jaki sposób API wymusza w 100% poprawny JSON (*Structured Outputs*) oraz dlaczego ten sam prompt przy `temperature=0` potrafi czasem zwrócić dwie różne odpowiedzi.

W tej lekcji napiszesz cały potok samplingu i maskowania logitów od zera w Pythonie, zobaczysz w `numpy` niełączność `float16` psującą determinizm oraz policzysz, jak kwantyzacja zamienia model `70B` wymagający trzech kart H100 w model mieszczący się na jednej karcie GPU.

## 1. Logity, `softmax` i filtry samplingu

Surowe logity mogą być dodatnie, ujemne lub równe zero i nie sumują się do 100%. Żeby zamienić je w rozkład prawdopodobieństwa, silnik inferencji stosuje funkcję **softmax** z parametrem **temperatury** (`temperature`, $T > 0$):

$$p_i = \frac{e^{z_i / T}}{\sum_j e^{z_j / T}}$$

W implementacji przed wywołaniem $e^x$ zawsze odejmujemy od wszystkich wykładników maksimum $M = \max_j(z_j / T)$, co matematycznie nie zmienia ułamka, ale chroni `float64` przed przepełnieniem (`OverflowError` / `inf`). Przy $T = 0$ nie dzielimy przez zero — stosujemy **wybór zachłanny** (ang. *greedy decoding*), czyli bez losowania bierzemy zawsze token o najwyższym logicie (`100%` szansy dla lidera). Obniżanie temperatury ($T = 0{,}2$) wzmacnia przewagę lidera, natomiast jej podnoszenie ($T = 1{,}5$) spłaszcza rozkład i podbija szanse kilkudziesięciu tysięcy niepasujących tokenów z długiego ogona słownika.

```mermaid
flowchart LR
    L["Surowe logity"] --> R["Kary za powtórzenia"]
    R --> M["Maskowanie logitów (Structured Outputs)"]
    M --> S["temperature + softmax"]
    S --> F["Filtry ogona: top_k / top_p / min_p"]
    F --> D["Losowanie tokenu (seed)"]
```

Aby zachować różnorodność przy wyższej temperaturze bez wpuszczania śmieciowych tokenów z ogona, silnik stosuje filtry przed losowaniem (a po odcięciu słabszych kandydatów renormalizuje prawdopodobieństwa do `100%`):

- **`top_k`** zostawia sztywną liczbę $k$ najlepszych tokenów. Jest prosty, ale ślepy na pewność modelu: gdy model jest w 99% pewien jednego słowa, `top_k=40` nadal dopuszcza 39 słabych kandydatów.
- **`top_p`** (*nucleus sampling*) bierze najmniejszy zbiór najlepszych tokenów, którego łączna szansa osiąga próg $p$ (np. `0,90`). Dla naszych przykładowych logitów (`NIP=4,2`, `konta=3,5`, `zamówienia=2,1`, `telefonu=0,8`, `smoka=-1,5`) przy `T=1,0` wystarczą tylko dwa tokeny (`NIP` `60,4%` + `konta` `30,0%` = `90,4%`).
- **`min_p`** odcina każdy token o szansie mniejszej niż `min_p` × $p_{\max}$. Próg skaluje się automatycznie względem lidera — gdy model jest pewny (`p_max=95%`), próg rośnie i blokuje szum; gdy rozważa wiele równorzędnych słów (`p_max=15%`), próg spada i zachowuje bogactwo języka.
- **Kary za powtórzenia** (`repeat_penalty` w silnikach open-weight, `frequency_penalty` i `presence_penalty` w OpenAI) obniżają logity tokenów już obecnych w tekście. Zwróć uwagę na pułapkę: dla dodatniego logitu `repeat_penalty` **dzieli** go przez karę ($4{,}2 / 1{,}5 = 2{,}8$), a dla ujemnego **mnoży** ($-1{,}5 \times 1{,}5 = -2{,}25$) — inaczej ujemny logit wzrósłby zamiast spaść! Co ważne w produkcji: **wysokie kary za powtórzenia psują generowanie JSON i kodu**, ponieważ znaki `"`, `:`, `,`, `{`, `}` oraz nazwy pól muszą powtarzać się w kółko.

## 2. Maskowanie logitów (*Constrained Decoding*): jak działają Structured Outputs pod spodem

W Module 5 będziesz wymuszać na OpenAI, Anthropic i Gemini odpowiedzi zgodne ze schematem `Pydantic v2` z niemal 100% niezawodnością. Bez znajomości logitów wygląda to jak magia po stronie dostawcy. Tymczasem mechanizm — zwany **dekodowaniem z ograniczeniem gramatycznym** (ang. *Constrained Decoding* / *Structured Outputs*) — jest zaskakująco prosty i działa dokładnie między warstwą logitów a funkcją `softmax`.

Silnik inferencji kompiluje Twój schemat JSON Schema (wygenerowany przez `Pydantic`) do deterministycznego automatu skończonego (*FSM*). Na każdym kroku generowania automat zna zbiór tokenów ze słownika, które mogą legalnie nastąpić w bieżącym miejscu dokumentu JSON. Jeśli model wygenerował właśnie fragment `{"status": `, a pole `status` ma typ `Literal["ok", "error"]`, automat oznacza jako dozwolone wyłącznie tokeny pasujące do `"ok"` i `"error"`, a **wszystkim pozostałym tokenom (np. `"może"`, nawet jeśli model wystawił mu najwyższy logit `5,0`!) wpisuje logit $-\infty$**.

Ponieważ $e^{-\infty} = 0$, po przejściu przez `softmax` niedozwolony token `"może"` dostaje dokładnie **`0,0%`** prawdopodobieństwa, a cała masa rozkłada się wyłącznie między `"ok"` (`66,8%`) i `"error"` (`33,2%`). Silnik po prostu fizycznie nie potrafi wylosować błędnej składni JSON.

> **Pułapka:** *Constrained Decoding* gwarantuje poprawność **składni** (JSON zawsze się sparsuje), ale **nie gwarantuje poprawności merytorycznej**! Jeśli model nie zna odpowiedzi, a schemat wymaga pola `kwota: int` bez dopuszczenia `None`, maskowanie logitów zmusi go do wpisania dowolnej liczby zamiast przyznania się do braku danych — dlatego w Module 5 zawsze projektujemy pola `Optional` / `Literal["brak_danych"]` oraz pole `uzasadnienie` przed polem `decyzja`.

## 3. Dlaczego `temperature=0` nie gwarantuje 100% determinizmu

Jednym z najczęstszych pytań na rozmowach rekrutacyjnych na stanowisko AI Engineera jest: *„ustawiłem `temperature=0` i stały `seed=42` w API, a model mimo to raz na kilkadziesiąt wywołań zwraca inną odpowiedź — dlaczego?”*. Powód nie leży w błędzie SDK, lecz w samej fizyce obliczeń równoległych na GPU:

1. **Niełączność arytmetyki zmiennoprzecinkowej (`FP16` / `BF16`):** w matematyce szkolnej $(a + b) + c = a + (b + c)$, ale w 16-bitowym formacie `float16` kolejność sumowania zmienia zaokrąglenie. W naszym teście `zademonstruj_nielacznosc_fp16` dodanie `1.0 + 0.0004 + 0.0004` daje **`1.000000`** w jednej kolejności i **`1.000977`** w drugiej!
2. **Dynamiczny *batching* na serwerach dostawcy:** Twój prompt trafia na GPU razem z losową liczbą zapytań innych klientów (*Continuous Batching*, Moduł 14). Zmiana rozmiaru wsadu zmienia rozkład wątków w jądrach CUDA i kolejność redukcji sum — co przesuwa logity na ostatnich miejscach po przecinku. Gdy dwa tokeny mają niemal równy logit, ta drobna różnica zmienia zwycięzcę w kroku *greedy decoding* (`T=0`), a od tego jednego słowa cała dalsza odpowiedź rozwidla się inaczej.
3. **Routing w modelach MoE:** w architekturach *Mixture of Experts* pojemność ekspertów na dany batch bywa ograniczona, więc sąsiednie zapytania z tego samego wsadu mogą subtelnie wpływać na to, który ekspert obsłuży Twój token.

Wniosek architektoniczny jest jednoznaczny: **nigdy nie pisz testów regresyjnych LLM jako `assert odpowiedz == "dokładny tekst"`**. Zamiast tego weryfikujesz kontrakty i własności przez deterministyczne walidatory oraz **Evals** na *Golden Dataset* (Moduł 11).

## 4. Kwantyzacja (`FP16` → `FP8` → `INT4`) oczami AI Engineera

Modele trenuje się zazwyczaj w 16-bitowym formacie zmiennoprzecinkowym (`BF16`/`FP16` = `2` bajty na wagę). **Kwantyzacja** (ang. *quantization*) zapisuje wyuczone wagi w mniejszej liczbie bitów (`FP8` = ~1 bajt, `INT4` / `AWQ` = ~0,5 bajta plus współczynniki skali na bloki wag). Jako AI Engineer nie musisz pisać jąder kwantyzacji, ale musisz rozumieć jej trzy skutki produkcyjne:

- **Ekonomia i liczba GPU:** jak liczy nasza funkcja `porownaj_kwantyzacje_vram`, model `70B` w `FP16` zajmuje `130,4 GiB` samych wag — z zapasem na KV Cache wymaga minimum **3 kart GPU 80 GB (H100)**. Ten sam model w `FP8` zajmuje `68,5 GiB` (schodzi do **2 kart**, a z krótszym kontekstem mieści się nawet w klastrze mniejszych GPU), natomiast w `INT4 (AWQ)` zajmuje zaledwie `35,9 GiB` i **mieści się na jednej karcie 80 GB**, tnąc koszt infrastruktury trzykrotnie!
- **Szybkość generowania (`tok/s`):** ponieważ faza *Decode* (Lekcja 2) jest ograniczona przepustowością pamięci VRAM, dwukrotnie mniejsze wagi (`FP8` zamiast `FP16` na tej samej karcie) oznaczają w przybliżeniu dwukrotnie szybsze czytanie wag i wyższą przepustowość `tok/s`.
- **Pułapka wartości odstających (*outliers*) i cicha degradacja:** w kwantyzacji blokowej wszystkie liczby w bloku dzielimy przez wspólną skalę wyznaczoną przez największą wartość bezwzględną w bloku. Jeśli 7 wag leży w przedziale `[-0,3; +0,3]`, a jedna waga (*outlier*) wynosi `12,0`, to w 4-bitowej siatce (`-7..+7`) skala rośnie do `12,0 / 7 = 1,71` i wszystkie małe wagi zostają brutalnie zaokrąglone do zera! Dlatego zbyt agresywna kwantyzacja (np. 2–3 bity, a czasem niechlujne 4 bity bez kalibracji `AWQ`) po cichu psuje precyzyjne zadania: skomplikowany JSON, kod źródłowy oraz niuanse języka polskiego. Zanim przełączysz produkcyjny model `vLLM` z `FP8` na `INT4`, zawsze przepuść zmianę przez bramkę ewaluacyjną z Modułu 11.

## 5. Kompletny kod, uruchomienie i weryfikacja

Wszystkie elementy tej lekcji — potok samplingu, maskowanie logitów, demonstracja niełączności `float16`, symulacja kwantyzacji blokowej z *outlierem* oraz kalkulator VRAM dla modelu `70B` — znajdują się w katalogu `code/03-sampling-i-kwantyzacja/`.

```toml
# plik: 03-sampling-i-kwantyzacja/pyproject.toml
[project]
name = "m03-sampling-i-kwantyzacja"
version = "0.1.0"
description = "Moduł 3, Lekcja 3: sampling, maskowanie logitów (Constrained Decoding), niełączność FP16 i kwantyzacja."
requires-python = ">=3.12"
dependencies = [
    "numpy>=2.2.0",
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
filterwarnings = ["error::RuntimeWarning"]
```

<details><summary>Pełny plik: <code>03-sampling-i-kwantyzacja/sampling_i_kwantyzacja.py</code></summary>

```python
# plik: 03-sampling-i-kwantyzacja/sampling_i_kwantyzacja.py
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray


@dataclass(frozen=True, slots=True)
class Kandydat:
    """Pojedynczy token kandydujący z surowym logitem i prawdopodobieństwem."""

    token: str
    logit: float
    prob: float = 0.0


def zastosuj_repeat_penalty(
    kandydaci: list[Kandydat],
    powtorzone: set[str],
    kara: float,
) -> list[Kandydat]:
    """Obniża logity powtórzonych tokenów (dodatnie dzieli, ujemne mnoży przez karę)."""
    if kara <= 0.0:
        raise ValueError(f"kara musi być > 0, otrzymano {kara}")
    if kara == 1.0 or not powtorzone:
        return list(kandydaci)
    wynik: list[Kandydat] = []
    for k in kandydaci:
        if k.token not in powtorzone:
            wynik.append(k)
            continue
        nowy_logit = k.logit / kara if k.logit > 0 else k.logit * kara
        wynik.append(Kandydat(token=k.token, logit=nowy_logit, prob=k.prob))
    return wynik


def maskuj_logity_dozwolone(
    kandydaci: list[Kandydat],
    dozwolone_tokeny: set[str],
) -> list[Kandydat]:
    """Constrained Decoding: ustawia -inf wszystkim tokenom naruszającym schemat/gramatykę.

    To dokładnie ten mechanizm stoi pod spodem 100% niezawodnych Structured Outputs:
    przed wywołaniem softmax silnik zeruje szanse niedozwolonych kontynuacji.
    """
    if not any(k.token in dozwolone_tokeny for k in kandydaci):
        raise ValueError("Żaden kandydat nie należy do zbioru dozwolonych tokenów")
    return [
        k if k.token in dozwolone_tokeny else Kandydat(token=k.token, logit=-math.inf, prob=0.0)
        for k in kandydaci
    ]


def softmax_z_temperatura(kandydaci: list[Kandydat], temperatura: float) -> list[Kandydat]:
    """Zamienia logity na rozkład prawdopodobieństw z uwzględnieniem temperatury."""
    if not kandydaci:
        raise ValueError("Lista kandydatów nie może być pusta")
    if temperatura < 0.0:
        raise ValueError("Temperatura nie może być ujemna")
    if temperatura == 0.0:
        najlepszy_idx = max(range(len(kandydaci)), key=lambda i: kandydaci[i].logit)
        return [
            Kandydat(token=k.token, logit=k.logit, prob=1.0 if i == najlepszy_idx else 0.0)
            for i, k in enumerate(kandydaci)
        ]

    skalowane = [k.logit / temperatura for k in kandydaci]
    maks = max(skalowane)
    if math.isinf(maks) and maks < 0:
        raise ValueError("Wszystkie logity zostały zamaskowane (-inf)")

    eksp = [0.0 if math.isinf(s) and s < 0 else math.exp(s - maks) for s in skalowane]
    suma = sum(eksp)
    return [
        Kandydat(token=k.token, logit=k.logit, prob=e / suma)
        for k, e in zip(kandydaci, eksp, strict=True)
    ]


def _sortuj_i_renormalizuj(kandydaci: list[Kandydat]) -> list[Kandydat]:
    posortowane = sorted(kandydaci, key=lambda k: k.prob, reverse=True)
    suma = sum(k.prob for k in posortowane)
    if suma <= 0.0:
        return posortowane
    return [Kandydat(token=k.token, logit=k.logit, prob=k.prob / suma) for k in posortowane]


def filtr_top_k(kandydaci: list[Kandydat], k: int) -> list[Kandydat]:
    posortowane = _sortuj_i_renormalizuj(kandydaci)
    if k <= 0 or k >= len(posortowane):
        return posortowane
    return _sortuj_i_renormalizuj(posortowane[:k])


def filtr_top_p(kandydaci: list[Kandydat], p: float) -> list[Kandydat]:
    posortowane = _sortuj_i_renormalizuj(kandydaci)
    if p >= 1.0 or not posortowane:
        return posortowane
    if p <= 0.0:
        return _sortuj_i_renormalizuj(posortowane[:1])
    wybrane: list[Kandydat] = []
    suma = 0.0
    for item in posortowane:
        wybrane.append(item)
        suma += item.prob
        if suma >= p:
            break
    return _sortuj_i_renormalizuj(wybrane)


def filtr_min_p(kandydaci: list[Kandydat], min_p: float) -> list[Kandydat]:
    posortowane = _sortuj_i_renormalizuj(kandydaci)
    if min_p <= 0.0 or not posortowane:
        return posortowane
    prog = min_p * posortowane[0].prob
    wybrane = [item for item in posortowane if item.prob >= prog]
    return _sortuj_i_renormalizuj(wybrane or posortowane[:1])


def zademonstruj_nielacznosc_fp16() -> tuple[float, float]:
    """Pokazuje, że (a + b) + c != a + (b + c) w arytmetyce FP16.

    Gdy na GPU zmienia się rozmiar batcha, zmienia się kolejność redukcji sum
    w mnożeniu macierzy FP16/BF16 — co przy niemal równych logitach potrafi
    zmienić wybrany token nawet przy temperature=0.
    """
    a = np.float16(1.0)
    b = np.float16(0.0004)
    c = np.float16(0.0004)
    lewo = float((a + b) + c)
    prawo = float(a + (b + c))
    return lewo, prawo


@dataclass(frozen=True, slots=True)
class WynikKwantyzacjiBloku:
    """Błąd odtworzenia bloku wag po kwantyzacji symetrycznej."""

    bity: int
    skala: float
    blad_sredni_mae: float
    blad_maksymalny: float


def kwantyzuj_blok_symetrycznie(
    wagi: NDArray[np.float64],
    bity: int,
) -> WynikKwantyzacjiBloku:
    """Kwantyzacja symetryczna bloku wag do liczby całkowitej ze znakiem (np. INT8 / INT4)."""
    if bity not in (4, 8):
        raise ValueError("Obsługiwane szerokości bitowe to 4 i 8")
    qmax = (1 << (bity - 1)) - 1  # 7 dla INT4, 127 dla INT8
    maks_abs = float(np.max(np.abs(wagi)))
    if maks_abs == 0.0:
        return WynikKwantyzacjiBloku(bity=bity, skala=1.0, blad_sredni_mae=0.0, blad_maksymalny=0.0)
    skala = maks_abs / qmax
    skwantyzowane = np.clip(np.round(wagi / skala), -qmax, qmax)
    odtworzone = skwantyzowane * skala
    roznice = np.abs(wagi - odtworzone)
    return WynikKwantyzacjiBloku(
        bity=bity,
        skala=skala,
        blad_sredni_mae=float(np.mean(roznice)),
        blad_maksymalny=float(np.max(roznice)),
    )


@dataclass(frozen=True, slots=True)
class ProfilKwantyzacjiVRAM:
    """Zapotrzebowanie na VRAM i sufit szybkości generowania dla danej precyzji."""

    format_wag: str
    vram_wag_gib: float
    min_gpu_80gb: int
    sufit_tok_na_s_h100: float


def porownaj_kwantyzacje_vram(
    parametry_b: float,
    przepustowosc_h100_gb_s: float = 3350.0,
) -> list[ProfilKwantyzacjiVRAM]:
    """Porównuje FP16, FP8 i INT4 (z narzutem skali ~10%) dla modelu o podanej liczbie mld wag."""
    if parametry_b <= 0.0:
        raise ValueError("parametry_b musi być > 0")
    formaty = [
        ("FP16 / BF16", 2.0),
        ("FP8 / INT8 ", 1.05),
        ("INT4 (AWQ) ", 0.55),
    ]
    wyniki: list[ProfilKwantyzacjiVRAM] = []
    for nazwa, bajty_na_param in formaty:
        bajty = parametry_b * 1e9 * bajty_na_param
        vram_gib = bajty / (1024**3)
        # Rezerwujemy ~25% VRAM GPU na KV Cache i aktywacje -> efektywnie 60 GiB/GPU na wagi.
        min_gpu = max(1, math.ceil(vram_gib / 60.0))
        sufit_tps = (przepustowosc_h100_gb_s * min_gpu * 1e9) / bajty
        wyniki.append(
            ProfilKwantyzacjiVRAM(
                format_wag=nazwa,
                vram_wag_gib=vram_gib,
                min_gpu_80gb=min_gpu,
                sufit_tok_na_s_h100=sufit_tps,
            )
        )
    return wyniki


def main() -> None:
    bazowe = [
        Kandydat("NIP", 4.2),
        Kandydat("konta", 3.5),
        Kandydat("zamówienia", 2.1),
        Kandydat("telefonu", 0.8),
        Kandydat("smoka", -1.5),
    ]
    print("=== 1. Sampling (T=1.0 -> filtry) ===")
    r1 = softmax_z_temperatura(bazowe, 1.0)
    print("  Bazowy:", ", ".join(f"{k.token}={k.prob * 100:.1f}%" for k in r1))
    po_min_p = filtr_min_p(r1, 0.05)
    print("  min_p=0.05:", ", ".join(f"{k.token}={k.prob * 100:.1f}%" for k in po_min_p))

    print("\n=== 2. Constrained Decoding (maskowanie logitów pod enum JSON) ===")
    kandydaci_enum = [
        Kandydat('"może"', 5.0),
        Kandydat('"ok"', 3.2),
        Kandydat('"error"', 2.5),
    ]
    zamaskowane = maskuj_logity_dozwolone(kandydaci_enum, {'"ok"', '"error"'})
    po_masce = softmax_z_temperatura(zamaskowane, 1.0)
    print("  Po masce:", ", ".join(f"{k.token}={k.prob * 100:.1f}%" for k in po_masce))

    lewo, prawo = zademonstruj_nielacznosc_fp16()
    print(f"\n=== 3. Niełączność FP16 ===\n  (a+b)+c = {lewo:.6f}  vs  a+(b+c) = {prawo:.6f}")

    print("\n=== 4. Kwantyzacja modelu 70B na GPU 80 GB (H100) ===")
    for p in porownaj_kwantyzacje_vram(70.0):
        print(
            f"  {p.format_wag} | VRAM wag={p.vram_wag_gib:6.1f} GiB | "
            f"min GPU 80GB={p.min_gpu_80gb} | sufit={p.sufit_tok_na_s_h100:5.1f} tok/s"
        )


if __name__ == "__main__":
    main()
```

</details>

<details><summary>Pełny plik testów: <code>03-sampling-i-kwantyzacja/test_sampling_i_kwantyzacja.py</code></summary>

```python
# plik: 03-sampling-i-kwantyzacja/test_sampling_i_kwantyzacja.py
from __future__ import annotations

import numpy as np
import pytest

from sampling_i_kwantyzacja import (
    Kandydat,
    filtr_min_p,
    filtr_top_k,
    filtr_top_p,
    kwantyzuj_blok_symetrycznie,
    maskuj_logity_dozwolone,
    porownaj_kwantyzacje_vram,
    softmax_z_temperatura,
    zademonstruj_nielacznosc_fp16,
    zastosuj_repeat_penalty,
)


def _bazowi_kandydaci() -> list[Kandydat]:
    return [
        Kandydat("NIP", 4.2),
        Kandydat("konta", 3.5),
        Kandydat("zamówienia", 2.1),
        Kandydat("telefonu", 0.8),
        Kandydat("smoka", -1.5),
    ]


def test_softmax_i_filtry_samplingu() -> None:
    greedy = softmax_z_temperatura(_bazowi_kandydaci(), 0.0)
    assert greedy[0].prob == 1.0
    assert greedy[1].prob == 0.0

    r1 = softmax_z_temperatura(_bazowi_kandydaci(), 1.0)
    assert sum(k.prob for k in r1) == pytest.approx(1.0)
    assert len(filtr_top_k(r1, 3)) == 3
    assert len(filtr_top_p(r1, 0.90)) == 2
    assert [k.token for k in filtr_min_p(r1, 0.05)] == ["NIP", "konta", "zamówienia"]


def test_repeat_penalty_dla_dodatniego_i_ujemnego_logitu() -> None:
    po = zastosuj_repeat_penalty(_bazowi_kandydaci(), {"NIP", "smoka"}, 1.5)
    assert po[0].logit == pytest.approx(4.2 / 1.5)
    assert po[4].logit == pytest.approx(-1.5 * 1.5)


def test_maskowanie_logitow_wymusza_schemat() -> None:
    kandydaci = [
        Kandydat('"może"', 5.0),
        Kandydat('"ok"', 3.2),
        Kandydat('"error"', 2.5),
    ]
    zamaskowane = maskuj_logity_dozwolone(kandydaci, {'"ok"', '"error"'})
    po_softmax = softmax_z_temperatura(zamaskowane, 1.0)
    mapa = {k.token: k.prob for k in po_softmax}
    assert mapa['"może"'] == 0.0
    assert mapa['"ok"'] + mapa['"error"'] == pytest.approx(1.0)
    assert mapa['"ok"'] > mapa['"error"']


def test_nielacznosc_fp16_zmienia_wynik() -> None:
    lewo, prawo = zademonstruj_nielacznosc_fp16()
    assert lewo != prawo


def test_outlier_psuje_kwantyzacje_int4_i_vram_70b() -> None:
    czysty = np.array([0.12, -0.25, 0.31, -0.18, 0.09, -0.22, 0.15, -0.28], dtype=np.float64)
    z_outlierem = np.array([0.12, -0.25, 0.31, -0.18, 0.09, -0.22, 0.15, 12.0], dtype=np.float64)

    wynik_czysty = kwantyzuj_blok_symetrycznie(czysty, bity=4)
    wynik_outlier = kwantyzuj_blok_symetrycznie(z_outlierem, bity=4)
    assert wynik_outlier.blad_sredni_mae > wynik_czysty.blad_sredni_mae * 5.0

    profile = porownaj_kwantyzacje_vram(70.0)
    assert profile[0].min_gpu_80gb == 3  # FP16 ~130 GiB -> min 3x 80 GB
    assert profile[2].min_gpu_80gb == 1  # INT4 ~36 GiB -> mieści się na 1x 80 GB
```

</details>

Uruchomienie weryfikacji z katalogu `03-fundamenty-llm-dla-ai-engineera/code/03-sampling-i-kwantyzacja/` (wewnątrz `nix-shell ../../shell.nix`):

```bash
uv sync && uv run ruff check . && uv run mypy . && uv run pytest -v
uv run python sampling_i_kwantyzacja.py
```

Prawdziwe wyjście z uruchomienia:

```text
=== 1. Sampling (T=1.0 -> filtry) ===
  Bazowy: NIP=60.4%, konta=30.0%, zamówienia=7.4%, telefonu=2.0%, smoka=0.2%
  min_p=0.05: NIP=61.8%, konta=30.7%, zamówienia=7.6%

=== 2. Constrained Decoding (maskowanie logitów pod enum JSON) ===
  Po masce: "może"=0.0%, "ok"=66.8%, "error"=33.2%

=== 3. Niełączność FP16 ===
  (a+b)+c = 1.000000  vs  a+(b+c) = 1.000977

=== 4. Kwantyzacja modelu 70B na GPU 80 GB (H100) ===
  FP16 / BF16 | VRAM wag= 130.4 GiB | min GPU 80GB=3 | sufit= 71.8 tok/s
  FP8 / INT8  | VRAM wag=  68.5 GiB | min GPU 80GB=2 | sufit= 91.2 tok/s
  INT4 (AWQ)  | VRAM wag=  35.9 GiB | min GPU 80GB=1 | sufit= 87.0 tok/s
```

## Ćwiczenia

1. **Próg zmiany lidera przy `repeat_penalty`.** Dla naszych bazowych logitów (`NIP=4,2`, `konta=3,5`) policz na kartce, od jakiej minimalnej wartości `repeat_penalty` (nałożonej na `"NIP"`) nowym liderem zostanie `"konta"`, a następnie potwierdź to w `pytest`.
2. **Dlaczego `Constrained Decoding` nie leczy halucynacji?** Załóżmy, że ekstraktor faktur używa *Structured Outputs* ze schematem `{"numer_nip": str, "kwota_netto": float}` (oba pola wymagane, bez `None`). Co zrobi maskowanie logitów, gdy wysłany dokument okaże się zwykłym mailem z podziękowaniem bez żadnej faktury? Jak naprawisz schemat?
3. **Dobór presetów samplingu.** Zaproponuj wartości `temperature`, `top_p`/`min_p` oraz kar za powtórzenia dla trzech usług: (a) klasyfikator zgłoszeń zwracający JSON, (b) asystent RAG odpowiadający z bazy procedur, (c) generator 5 wariantów nagłówków marketingowych.

<details><summary>Rozwiązania referencyjne</summary>

1. **Wyliczenie:** `"konta"` wyprzedzi `"NIP"`, gdy $4{,}2 / c < 3{,}5 \implies c > 4{,}2 / 3{,}5 = \mathbf{1{,}20}$. Dla `kara=1.21` nowy logit `"NIP"` wynosi `3,471` i liderem zostaje `"konta"`.
2. **Diagnoza i naprawa:** maskowanie logitów zmusi model do wygenerowania składniowo poprawnego JSON-a z zmyślonym numerem NIP i losową kwotą (`0.0` lub przypadkowa liczba), bo automat nie dopuszcza pominięcia wymaganych pól. Naprawa: dodać pole dyskryminujące `czy_dokument_jest_faktura: bool` (lub `status: Literal["ok", "nie_dotyczy"]`) przed polami kwotowymi oraz uczynić `numer_nip: str | None = None` i `kwota_netto: float | None = None`.
3. **Presety:**
   - **(a) Klasyfikator JSON:** `temperature=0.0`, kary za powtórzenia wyłączone (`1.0` / `0.0`) — maksymalna powtarzalność i brak psucia powtarzalnych kluczy JSON.
   - **(b) RAG z procedur:** `temperature=0.2–0.4`, `top_p=0.95` (lub `min_p=0.05`), brak/minimalna kara za powtórzenia — wierność faktom przy naturalnym stylu.
   - **(c) 5 nagłówków:** `temperature=0.9–1.1`, `min_p=0.08` (lub `top_p=0.95`), lekka kara za powtórzenia (`presence_penalty=0.2` / `repeat_penalty=1.08`) — różnorodność bez wpadania w śmieciowy ogon słownika.

</details>

## Ściągawka

| Mechanizm / parametr | Co robi pod spodem | Praktyczne zalecenie dla AI Engineera |
| :--- | :--- | :--- |
| **`temperature`** | Dzieli logity przed `softmax` (`0` = greedy) | `0.0` dla JSON/ekstrakcji, `0.2–0.5` dla RAG, `0.9–1.1` dla wariantów kreatywnych |
| **`top_k` / `top_p` / `min_p`** | Ucinają śmieciowy ogon słownika przed losowaniem | Preferuj `min_p` (w open-weight) lub `top_p=0.95`; unikaj wysokiej temperatury bez filtra |
| **Kary za powtórzenia** | Obniżają logity powtórzonych tokenów | Wyłączaj dla JSON, SQL i kodu — inaczej model psuje składnię |
| **Maskowanie logitów** | Wpisuje $-\infty$ niedozwolonym tokenom przed `softmax` | Gwarantuje składnię *Structured Outputs*, ale wymaga pól `None` / `brak_danych` przeciw halucynacjom |
| **Granice determinizmu** | Niełączność `FP16` + *batching* GPU + MoE | Testuj systemy przez **Evals** (Moduł 11), nigdy `assert text == expected` |
| **Kwantyzacja (`FP8`/`INT4`)** | Mniej bitów na wagę → mniej VRAM i szybszy *Decode* | `70B` spada z 3 GPU (`FP16`) do 1 GPU (`INT4`); zawsze sprawdzaj jakość na *Golden Dataset* |

## Podsumowanie

1. Sampling przekształca surowe logity ze słownika w prawdopodobieństwa przez `softmax` z temperaturą i filtry ogona (`top_k`, `top_p`, `min_p`). Wysokie kary za powtórzenia są szkodliwe dla JSON i kodu.
2. *Structured Outputs* nie są magią promptu — to deterministyczne **maskowanie logitów** ($-\infty$ dla niedozwolonych tokenów przed `softmax`), które wymusza składnię, lecz nie zastępuje jawnego pola „brak danych”.
3. Nawet przy `temperature=0` arytmetyka `FP16`/`BF16`, dynamiczny *batching* na GPU i routing MoE mogą zmienić wynik — stąd produkcyjna konieczność **Evals**.
4. Kwantyzacja (`FP8`, `INT4`) radykalnie obniża wymagania VRAM i koszt GPU (model `70B` z 3 do 1 karty 80 GB), ale wartości odstające (*outliers*) potrafią zwiększać błąd kwantyzacji, dlatego każdą zmianę precyzji weryfikuje się na własnym zbiorze testowym.

---

**Poprzednia lekcja:** [2. Od tekstu do pamięci kontekstu: tokenizacja BPE, Attention/GQA, KV Cache i Prefill vs Decode](02-tokenizacja-attention-kv-cache-i-prefill-decode.md) · **Następny moduł:** [Moduł 4: Modele Frontier (OpenAI, Anthropic Claude, Google Gemini) i Multi-Provider Routing](../04-frontier-api-multi-provider/README.md) · [Spis treści modułu](README.md) · [Spis treści serii](../README.md)
