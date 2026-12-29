---
id: llm-eng-03-02
title: Od tekstu do pamięci kontekstu — tokenizacja BPE, Attention/GQA, KV Cache i Prefill vs Decode
difficulty: Podstawowy
section: Część II — Fundamenty LLM i Rdzeń LLM Engineeringu
prerequisites:
  - 01-jak-powstaje-llm-bezstanowosc-i-halucynacje.md
---

# 2. Od tekstu do pamięci kontekstu: tokenizacja BPE, Attention/GQA, KV Cache i Prefill vs Decode

## Informacje o module

- **Poziom trudności:** Podstawowy.
- **Wymagania wstępne:** [Lekcja 1: Czym jest LLM i bezstanowość API](01-jak-powstaje-llm-bezstanowosc-i-halucynacje.md) oraz podstawy `numpy` z [Modułu 2](../02-python-async-fastapi-dane/03-numpy-pandas-wektory-i-ewaluacje.md). Nie potrzebujesz znajomości rachunku różniczkowego ani sieci neuronowych.
- **Cele nauki:** Po tej lekcji potrafisz:
  1. Zaimplementować minimalny tokenizer bajtowy **BPE** (*Byte Pair Encoding*) w czystym Pythonie i policzyć realny wpływ narzutu tokenów języka polskiego na koszt API oraz pojemność okna kontekstowego.
  2. Odróżnić **embeddingi tokenów** wewnątrz Transformera od osobnych **modeli embeddingowych** używanych do wyszukiwania dokumentów w RAG.
  3. Zaimplementować *Scaled Dot-Product Self-Attention* z maską przyczynową w `numpy`, wyjaśnić oszczędności pamięci z *Grouped Query Attention* (GQA) oraz techniczne źródło efektu *Lost in the Middle*.
  4. Policzyć rozmiar bufora **KV Cache** ze wzoru oraz odróżnić fazy **Prefill** (*compute-bound*, wyznacza **TTFT**) i **Decode** (*memory-bandwidth-bound*, wyznacza **ITL / `tok/s`**).

---

Kiedy zespół uruchamia pierwszą aplikację na API Frontier w języku polskim, szybko natrafia na trzy pozornie niezwiązane niespodzianki. Po pierwsze, rachunki za polskie dokumenty są o 40–90% wyższe niż szacowano na podstawie angielskich przykładów z dokumentacji. Po drugie, wklejenie 80-stronicowego regulaminu do okna `128k` powoduje zauważalne spowolnienie pierwszego tokenu, a model potrafi przeoczyć pojedyncze zdanie ze środka dokumentu. Po trzecie, po wdrożeniu *Prompt Caching* nagle ten sam 80-stronicowy prompt odpowiada pięć razy szybciej i dziesięć razy taniej.

Wszystkie te zjawiska wynikają z czterech prostych mechanizmów wewnątrz architektury **Transformera**: tokenizacji BPE, mechanizmu uwagi (*Self-Attention*) z GQA, bufora **KV Cache** oraz rozdziału inferencji na dwie fazy — **Prefill** i **Decode**. W tej lekcji zbudujesz rdzeń każdego z nich w czystym Pythonie i `numpy`, dzięki czemu zarówno *Prompt Caching* (Moduł 4), *Context Engineering* (Moduł 5), jak i *PagedAttention* w `vLLM` (Moduł 14) staną się całkowicie przejrzyste.

```mermaid
flowchart LR
    T["Tekst UTF-8"] --> B["Tokenizer BPE (ID tokenów)"]
    B --> E["Embeddingi tokenów"]
    E --> A["Warstwy Transformera (Self-Attention GQA + KV Cache)"]
    A --> O["Logity kolejnego tokenu"]
```

## 1. Tokenizacja BPE: dlaczego LLM nie widzi liter i dlaczego polski kosztuje więcej

Sieć neuronowa nie operuje na znakach ani słowach — przyjmuje wyłącznie ciąg liczb całkowitych zwanych identyfikatorami **tokenów** (ang. *token IDs*). Zamianą napisu na ciąg liczb zajmuje się deterministyczny program uruchamiany przed pierwszą warstwą modelu: **tokenizer** (ang. *tokenizer*). Niemal wszystkie współczesne LLM używają algorytmu **BPE** (ang. *Byte Pair Encoding*, kodowanie par bajtów).

BPE zaczyna budowę słownika od 256 pojedynczych bajtów UTF-8 (`0..255`), a następnie na ogromnym korpusie treningowym w pętli wyszukuje najczęściej występującą parę sąsiednich symboli i scala ją w nowy token o kolejnym numerze ID (`256`, `257`, ...), aż osiągnie docelowy rozmiar słownika (np. `100 000–200 000` wpisów w modelach Frontier). Ponieważ bazą jest wszystkie 256 bajtów, tokenizer nigdy nie wyrzuca błędu „nieznanego znaku” (`<UNK>`) — nawet rzadkie emoji czy nietypowy symbol waluty (`€`) rozpadają się po prostu na swoje surowe bajty UTF-8 i dekodują się bezstratnie z powrotem do identycznego napisu.

Z tego mechanizmu wynikają trzy twarde fakty, o których AI Engineer musi pamiętać każdego dnia:

1. **LLM nie widzi pojedynczych liter:** słowo `"strawberry"` albo `"faktura"` trafia do sieci jako jeden lub dwa numery całkowite (np. `[496, 675, 15717]`), a nie tablica dziesięciu liter. Dlatego modele słabo radzą sobie z liczeniem liter w wyrazach, odwracaniem napisów czy ręczną arytmetyką na długich liczbach — takie zadania należy zawsze delegować do kodu lub narzędzia (Moduł 8).
2. **Język polski jest wyraźnie droższy w tokenach:** po pierwsze, polskie znaki diakrytyczne (`ą, ć, ę, ł, ń, ó, ś, ź, ż`) zajmują w UTF-8 po **dwa bajty**, podczas gdy angielskie litery ASCII zajmują jeden bajt. Po drugie, w korpusach treningowych modeli Frontier dominuje angielski i kod źródłowy, więc częste angielskie słowa biznesowe (`invoice`, `confidentiality`) mieszczą się w jednym tokenie, a polskie słowa z odmianą przez przypadki rozpadają się na dwa do czterech podwyrazów. W praktyce na produkcyjnych modelach Frontier polski tekst zużywa o **40–90% więcej tokenów** niż angielski o tej samej treści.
3. **Przeliczenie na dolary:** jeśli analizujesz miesięcznie `100 000` polskich dokumentów po `1 000` słów każdy, to przy angielskim przeliczniku (`~1,33` tokenu/słowo) wysłałbyś `133M` tokenów (`\$399` przy stawce `\$3 / 1M`), podczas gdy po polsku (`~2,2` tokenu/słowo) wyślesz ok. `220M` tokenów (`\$660` — o **\$261/mies. więcej** i niemal o tyle samo mniejsza pojemność okna kontekstowego). W naszym ręcznym `MiniBPE` z zaledwie 80 połączeniami na korpusie anglojęzycznym efekt jest jeszcze wyraźniejszy: `15` tokenów po angielsku wobec `57` po polsku (`+280%`).

## 2. Embeddingi tokenów kontra embeddingi dokumentów (nie myl ich!)

W literaturze AI słowo **embedding** występuje w dwóch zupełnie różnych miejscach i początkujący często je mylą. Pierwszym miejscem jest **pierwsza warstwa samego LLM** (*token embedding*): tablica zamieniająca każdy pojedynczy numer tokenu na wektor liczb zmiennoprzecinkowych (np. 4 096 liczb w modelu klasy 8B). Jest to wewnętrzna reprezentacja modelu, do której nie masz dostępu przez standardowe API czatu i która przed przejściem przez warstwy uwagi nie zna jeszcze kontekstu zdania.

Drugim miejscem są osobne **modele embeddingowe** (np. `text-embedding-3-small`, `gemini-embedding`, `bge-m3`), które poznasz w Module 6 (RAG). Taki model bierze cały akapit lub pytanie i zwraca **jeden wektor** (np. `1 536` liczb) reprezentujący znaczenie całego fragmentu — dzięki czemu możesz liczyć podobieństwo kosinusowe między pytaniem a dokumentami w `pgvector` lub `Qdrant`.

## 3. Self-Attention, GQA i skąd bierze się efekt *Lost in the Middle*

Sam embedding tokenu nie wie, co znaczy słowo `"zamek"` — czy chodzi o zamek w drzwiach, czy o zamek królewski. Dopiero **mechanizm uwagi** (ang. *Scaled Dot-Product Self-Attention*) pozwala każdemu tokenowi zajrzeć w poprzedzające go tokeny i złożyć z nich kontekstową reprezentację. W każdej warstwie Transformera wektor tokenu jest rzutowany na trzy role: zapytanie $Q$ (*czego szukam?*), klucz $K$ (*co oferuję?*) oraz wartość $V$ (*jaką informację przekażę?*):

$$\text{Attention}(Q, K, V) = \text{softmax}\left(\frac{Q K^T}{\sqrt{d_k}} + M\right) V$$

Macierz $M$ to **maska przyczynowa** (ang. *causal mask*), która nad przekątną wpisuje $-\infty$. Dzięki niej w architekturze *decoder-only* token na pozycji $i$ może zwracać uwagę wyłącznie na siebie i na tokeny wcześniejsze ($0 \dots i$), nigdy nie podglądając przyszłości. Dzielenie przez $\sqrt{d_k}$ zapobiega sytuacji, w której iloczyny skalarne dla dużych wektorów stają się tak ogromne, że `softmax` zamienia się w sztywną funkcję skokową i gubi subtelne zależności.

Mechanizm uwagi tłumaczy od razu, dlaczego **długie okno kontekstowe nie jest darmowe ani jakościowo, ani obliczeniowo**. Po pierwsze, pełna macierz uwagi porównuje każdy token z każdym wcześniejszym, więc jej koszt w fazie przetwarzania promptu rośnie kwadratowo ($`O(N^2)`$) z długością promptu. Po drugie, wagi `softmax` w jednym wierszu zawsze sumują się do `1,0` — gdy w oknie leży `100 000` tokenów szumu, uwaga ulega rozmyciu (*attention dilution*), co bezpośrednio prowadzi do obserwowanego w praktyce efektu ***Lost in the Middle* / *Context Rot*** (o którym w Module 5): model wyraźnie gorzej wyciąga pojedynczy fakt schowany w środku długiego dokumentu niż z dobrze przyciętego kontekstu 4–8 tysięcy tokenów.

Żeby nie przechowywać ogromnych macierzy kluczy i wartości dla wszystkich głowic uwagi osobno, współczesne LLM stosują **GQA** (ang. *Grouped Query Attention*): grupa głowic zapytań $Q$ (np. 4 głowice) współdzieli jedną wspólną parę głowic $K$ i $V$, zmniejszając rozmiar pamięci kontekstu czterokrotnie przy praktycznie zerowej utracie jakości.

## 4. KV Cache oraz dwie fazy inferencji: Prefill (TTFT) kontra Decode (ITL)

Gdy model generuje odpowiedź słowo po słowie, przy tworzeniu 500. tokenu odpowiedzi musi znać wektory $K$ i $V$ wszystkich wcześniejszych tokenów promptu i odpowiedzi. Zamiast liczyć je za każdym razem od zera, silnik inferencji odkłada je w pamięci VRAM w buforze **KV Cache**. Jego dokładny rozmiar w bajtach opisuje wzór:

$$\text{KV Cache} = 2 \times \text{warstwy} \times \text{głowice KV} \times \text{wymiar głowicy} \times \text{bajty na element} \times \text{kontekst} \times \text{sloty}$$

Policzmy to dla typowej architektury klasy **8B** (32 warstwy, 32 głowice $Q$, 8 głowic $KV$ czyli GQA `4:1`, wymiar głowicy `128`, precyzja `FP16` = `2` bajty):
- 1 token zajmuje $2 \times 32 \times 8 \times 128 \times 2\text{ B} = 131\thinspace 072\text{ B} = \mathbf{128\text{ KiB}}$,
- okno `4 096` tokenów dla 1 użytkownika to `512 MiB`,
- okno `131 072` tokenów (`128k`) dla **jednego** użytkownika to już **16 GiB samego KV Cache** — więcej niż zajmują wszystkie wagi tego 8-miliardowego modelu (`14,9 GiB`)!

Ten podział odsłania najważniejszą tajemnicę wydajności LLM: **każde zapytanie składa się z dwóch fizycznie różnych faz na GPU**:

- **Faza 1 — *Prefill* (przetwarzanie promptu):** wszystkie tokeny promptu są znane z góry, więc GPU mnoży je równolegle w wielkich macierzach. Faza jest ograniczona **mocą obliczeniową GPU** (*compute-bound*, TFLOPS) i wyznacza **TTFT** (*Time To First Token*). Im dłuższy prompt, tym liniowo (a przy bardzo długich kontekstach kwadratowo) dłuższy czas oczekiwania na pierwszy token. I dokładnie tutaj wchodzi **Prompt Caching** (Moduł 4): jeśli prefiks jest już policzony w KV Cache serwera, faza *Prefill* dla tego prefiksu zostaje pominięta, a TTFT spada wielokrotnie!
- **Faza 2 — *Decode* (generowanie odpowiedzi):** tokeny powstają sekwencyjnie, jeden po drugim. W każdym kroku GPU musi odczytać z pamięci VRAM **wszystkie aktywne wagi modelu plus bieżący KV Cache**, wykonując na nich stosunkowo mało mnożeń. Faza jest ograniczona **przepustowością pamięci VRAM** (*memory-bandwidth-bound*, GB/s) i wyznacza **ITL** (*Inter-Token Latency*) oraz prędkość streamingu (`tok/s`). Dlatego w naszym estymatorze dla modelu `8B FP16` na GPU o efektywnej przepustowości `900 GB/s` i mocy `150 TFLOPS` prompt `8 192` tokenów daje `TTFT = 873,8 ms`, a generowanie idzie z prędkością `52,7 tok/s` (`ITL = 19,0 ms/tok`). I właśnie dlatego serwer `vLLM` (Moduł 14) stosuje **Continuous Batching** oraz **PagedAttention**: skoro w fazie *Decode* i tak odczytujemy z VRAM te same wagi dla jednego użytkownika, możemy jednocześnie obsłużyć kilkudziesięciu użytkowników za jednym odczytem wag!

> **Kiedy NIE używać długiego okna kontekstowego?** Gdy potrafisz wcześniej zawęzić dane wyszukiwarką (RAG, Moduł 6) albo ekstrakcją do kilku kluczowych fragmentów. Wysłanie 50 000 zbędnych tokenów naraz podbija TTFT, zwiększa rozmiar KV Cache (spowalniając *Decode*), rozmywa uwagę (*Lost in the Middle*) i mnoży rachunek API.

## 5. Kompletny kod, uruchomienie i weryfikacja

Wszystkie cztery mechanizmy — ręczny `MiniBPE`, `self_attention_numpy` z maską przyczynową, kalkulator `oblicz_kv_cache_bajty` oraz model dachowy `oszacuj_prefill_i_decode` — leżą w katalogu `code/02-tokeny-attention-kv/`.

```toml
# plik: 02-tokeny-attention-kv/pyproject.toml
[project]
name = "m03-tokeny-attention-kv"
version = "0.1.0"
description = "Moduł 3, Lekcja 2: ręczny BPE (EN vs PL), Self-Attention w NumPy, KV Cache/GQA i Prefill vs Decode."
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

<details><summary>Pełny plik: <code>02-tokeny-attention-kv/mechanizmy_transformera.py</code></summary>

```python
# plik: 02-tokeny-attention-kv/mechanizmy_transformera.py
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray


class MiniBPE:
    """Minimalny tokenizer bajtowy BPE (Byte Pair Encoding) napisany od zera.

    Startuje od 256 pojedynczych bajtów UTF-8 (0..255), dzięki czemu nigdy nie
    wyrzuca błędu nieznanego znaku (<UNK>). Podczas treningu łączy najczęstsze
    pary sąsiednich tokenów w nowe symbole o ID >= 256.
    """

    def __init__(self) -> None:
        self.polaczenia: list[tuple[tuple[int, int], int]] = []
        self.slownik: dict[int, bytes] = {i: bytes([i]) for i in range(256)}

    def trenuj(self, korpus: str, liczba_polaczen: int) -> None:
        if liczba_polaczen < 0:
            raise ValueError("liczba_polaczen musi być >= 0")
        sekwencja: list[int] = list(korpus.encode("utf-8"))
        self.polaczenia = []
        self.slownik = {i: bytes([i]) for i in range(256)}

        for krok in range(liczba_polaczen):
            if len(sekwencja) < 2:
                break
            pary = Counter(zip(sekwencja, sekwencja[1:], strict=False))
            najczestsza_para, ile = max(pary.items(), key=lambda x: (x[1], -x[0][0], -x[0][1]))
            if ile < 2:
                break
            nowy_id = 256 + krok
            self.polaczenia.append((najczestsza_para, nowy_id))
            self.slownik[nowy_id] = self.slownik[najczestsza_para[0]] + self.slownik[
                najczestsza_para[1]
            ]
            sekwencja = self._zastap_pare(sekwencja, najczestsza_para, nowy_id)

    @staticmethod
    def _zastap_pare(sekwencja: list[int], para: tuple[int, int], nowy_id: int) -> list[int]:
        wynik: list[int] = []
        i = 0
        n = len(sekwencja)
        while i < n:
            if i + 1 < n and sekwencja[i] == para[0] and sekwencja[i + 1] == para[1]:
                wynik.append(nowy_id)
                i += 2
            else:
                wynik.append(sekwencja[i])
                i += 1
        return wynik

    def koduj(self, tekst: str) -> list[int]:
        sekwencja: list[int] = list(tekst.encode("utf-8"))
        for para, nowy_id in self.polaczenia:
            sekwencja = self._zastap_pare(sekwencja, para, nowy_id)
        return sekwencja

    def dekoduj(self, tokeny: list[int]) -> str:
        surowe = b"".join(self.slownik[t] for t in tokeny)
        return surowe.decode("utf-8", errors="replace")


def self_attention_numpy(
    q: NDArray[np.float64],
    k: NDArray[np.float64],
    v: NDArray[np.float64],
    *,
    maska_przyczynowa: bool = True,
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """Scaled Dot-Product Self-Attention: softmax(Q K^T / sqrt(d_k)) V.

    Gdy maska_przyczynowa=True (jak w decoder-only LLM), każdy token może
    zwracać uwagę wyłącznie na siebie i tokeny wcześniejsze (górny trójkąt = -inf).
    """
    if q.ndim != 2 or k.ndim != 2 or v.ndim != 2:
        raise ValueError("Q, K i V muszą być macierzami 2D (seq_len, d)")
    if q.shape[1] != k.shape[1] or k.shape[0] != v.shape[0]:
        raise ValueError("Niezgodne wymiary macierzy Q, K, V")

    d_k = float(q.shape[1])
    wyniki = (q @ k.T) / np.sqrt(d_k)

    if maska_przyczynowa:
        seq_len = q.shape[0]
        gorny_trojkat = np.triu(np.ones((seq_len, seq_len), dtype=bool), k=1)
        wyniki = np.where(gorny_trojkat, -np.inf, wyniki)

    # Numerycznie stabilny softmax po ostatniej osi (wierszach).
    maks = np.max(wyniki, axis=-1, keepdims=True)
    eksp = np.exp(wyniki - maks)
    wagi: NDArray[np.float64] = eksp / np.sum(eksp, axis=-1, keepdims=True)
    wyjscie: NDArray[np.float64] = wagi @ v
    return wyjscie, wagi


@dataclass(frozen=True, slots=True)
class ArchitekturaLLM:
    """Parametry warstw Transformera decydujące o rozmiarze KV Cache."""

    nazwa: str
    warstwy: int
    glowice_q: int
    glowice_kv: int
    wymiar_glowicy: int

    @property
    def wspolczynnik_gqa(self) -> float:
        return self.glowice_q / self.glowice_kv


def oblicz_kv_cache_bajty(
    arch: ArchitekturaLLM,
    kontekst: int,
    bajty_na_element: int = 2,
    sloty: int = 1,
) -> int:
    """Wzór: 2 (K i V) * warstwy * glowice_kv * wymiar_glowicy * bajty * kontekst * sloty."""
    if kontekst <= 0 or bajty_na_element <= 0 or sloty <= 0:
        raise ValueError("kontekst, bajty_na_element i sloty muszą być > 0")
    na_token = 2 * arch.warstwy * arch.glowice_kv * arch.wymiar_glowicy * bajty_na_element
    return na_token * kontekst * sloty


@dataclass(frozen=True, slots=True)
class SzacunekInferencji:
    """Przybliżone czasy obu faz inferencji dla jednego żądania na GPU."""

    ttft_ms: float
    itl_ms: float
    decode_tok_na_s: float


def oszacuj_prefill_i_decode(
    parametry_aktywne_b: float,
    bajty_na_parametr: float,
    tokeny_promptu: int,
    kv_cache_bajty: int,
    efektywne_tflops_gpu: float,
    efektywna_przepustowosc_gb_s: float,
) -> SzacunekInferencji:
    """Model dachowy (roofline) dla faz Prefill (compute-bound) i Decode (memory-bound).

    - Prefill przetwarza wszystkie tokeny promptu równolegle: koszt ~ 2 * P * N_prompt FLOPs.
    - Decode generuje po 1 tokenie: w każdym kroku GPU musi odczytać całe aktywne wagi + KV Cache.
    """
    if (
        parametry_aktywne_b <= 0
        or bajty_na_parametr <= 0
        or tokeny_promptu <= 0
        or efektywne_tflops_gpu <= 0
        or efektywna_przepustowosc_gb_s <= 0
    ):
        raise ValueError("Wszystkie parametry wydajnościowe muszą być dodatnie")

    # 2 * P_aktywne * N_prompt operacji zmiennoprzecinkowych.
    flops_prefill = 2.0 * (parametry_aktywne_b * 1e9) * tokeny_promptu
    ttft_s = flops_prefill / (efektywne_tflops_gpu * 1e12)

    # W kroku decode (batch=1) odczytujemy z VRAM wagi + aktualny KV Cache.
    bajty_odczytu = parametry_aktywne_b * 1e9 * bajty_na_parametr + kv_cache_bajty
    itl_s = bajty_odczytu / (efektywna_przepustowosc_gb_s * 1e9)
    return SzacunekInferencji(
        ttft_ms=ttft_s * 1000.0,
        itl_ms=itl_s * 1000.0,
        decode_tok_na_s=1.0 / itl_s,
    )


def main() -> None:
    korpus_en = (
        "The invoice payment system processes financial records and validates "
        "customer billing requests automatically. " * 25
        + "Faktura za usługi. "
    )
    bpe_en = MiniBPE()
    bpe_en.trenuj(korpus_en, liczba_polaczen=80)

    zdanie_en = "The invoice payment system validates customer billing records."
    zdanie_pl = "System płatności faktur weryfikuje dokumenty księgowe klientów."
    tok_en = bpe_en.koduj(zdanie_en)
    tok_pl = bpe_en.koduj(zdanie_pl)
    narzut = (len(tok_pl) / len(tok_en) - 1.0) * 100.0
    print("=== 1. MiniBPE (korpus anglojęzyczny, 80 połączeń) ===")
    print(f"  EN: {len(tok_en)} tokenów | PL: {len(tok_pl)} tokenów | narzut PL: {narzut:+.1f}%")

    print("\n=== 2. KV Cache dla architektury 8B (32 warstwy, GQA 4:1, FP16) ===")
    llama_8b = ArchitekturaLLM(
        "Klasa-8B",
        warstwy=32,
        glowice_q=32,
        glowice_kv=8,
        wymiar_glowicy=128,
    )
    for ctx in (4096, 32768, 131072):
        mib = oblicz_kv_cache_bajty(llama_8b, ctx, bajty_na_element=2, sloty=1) / (1024**2)
        print(f"  ctx={ctx:>6} (1 slot) -> {mib:7.1f} MiB ({mib / 1024:.2f} GiB)")

    print("\n=== 3. Prefill (TTFT) vs Decode (ITL): 8B FP16 na GPU 900 GB/s, 150 TFLOPS ===")
    kv_8k = oblicz_kv_cache_bajty(llama_8b, 8192, bajty_na_element=2, sloty=1)
    szacunek = oszacuj_prefill_i_decode(
        parametry_aktywne_b=8.0,
        bajty_na_parametr=2.0,
        tokeny_promptu=8192,
        kv_cache_bajty=kv_8k,
        efektywne_tflops_gpu=150.0,
        efektywna_przepustowosc_gb_s=900.0,
    )
    print(
        f"  Prompt 8192 tok -> TTFT={szacunek.ttft_ms:.1f} ms | "
        f"ITL={szacunek.itl_ms:.1f} ms/tok ({szacunek.decode_tok_na_s:.1f} tok/s)"
    )


if __name__ == "__main__":
    main()
```

</details>

<details><summary>Pełny plik testów: <code>02-tokeny-attention-kv/test_mechanizmy_transformera.py</code></summary>

```python
# plik: 02-tokeny-attention-kv/test_mechanizmy_transformera.py
from __future__ import annotations

import numpy as np
import pytest

from mechanizmy_transformera import (
    ArchitekturaLLM,
    MiniBPE,
    oblicz_kv_cache_bajty,
    oszacuj_prefill_i_decode,
    self_attention_numpy,
)


def test_mini_bpe_roundtrip_i_narzut_polskiego() -> None:
    korpus_en = (
        "The invoice payment system processes financial records and validates "
        "customer billing requests automatically. " * 20
        + "Faktura. "
    )
    bpe = MiniBPE()
    bpe.trenuj(korpus_en, liczba_polaczen=70)

    tekst_en = "The invoice payment system validates customer billing records."
    tekst_pl = "System płatności faktur weryfikuje dokumenty księgowe klientów."
    tok_en = bpe.koduj(tekst_en)
    tok_pl = bpe.koduj(tekst_pl)

    # Roundtrip bez utraty nawet polskich znaków diakrytycznych i emoji.
    assert bpe.dekoduj(tok_pl) == tekst_pl
    assert bpe.dekoduj(bpe.koduj("Zażółć gęślą jaźń — €")) == "Zażółć gęślą jaźń — €"
    # Na korpusie anglojęzycznym polski wymaga zauważalnie więcej tokenów.
    assert len(tok_pl) > len(tok_en) * 1.4


def test_self_attention_maska_przyczynowa_i_kontekst() -> None:
    # 3 tokeny: ["stare", "drzwi", "zamek"] (d_k = 2).
    q = np.array([[0.0, 1.0], [1.0, 0.0], [2.0, 0.0]], dtype=np.float64)
    k = np.array([[0.0, 1.0], [2.0, 0.0], [0.0, 0.0]], dtype=np.float64)
    v = np.array([[10.0, 0.0], [0.0, 10.0], [0.0, 0.0]], dtype=np.float64)

    wyjscie, wagi = self_attention_numpy(q, k, v, maska_przyczynowa=True)

    # Maska przyczynowa: token 0 nie może patrzeć na tokeny 1 i 2 (waga = 0).
    assert wagi[0, 1] == 0.0
    assert wagi[0, 2] == 0.0
    assert wagi[1, 2] == 0.0
    # Wiersze wag sumują się do 1.0.
    assert np.allclose(np.sum(wagi, axis=-1), 1.0)
    # Token "zamek" (wiersz 2) skupia najwięcej uwagi na "drzwi" (kolumna 1).
    assert wagi[2, 1] > 0.80
    assert wyjscie[2, 1] > wyjscie[2, 0]


def test_kv_cache_wzor_i_gqa() -> None:
    arch = ArchitekturaLLM("Klasa-8B", warstwy=32, glowice_q=32, glowice_kv=8, wymiar_glowicy=128)
    assert arch.wspolczynnik_gqa == 4.0
    # 2 * 32 * 8 * 128 * 2 B = 131 072 B (128 KiB) na token -> dla 4096 tokenów dokładnie 512 MiB.
    bajty = oblicz_kv_cache_bajty(arch, kontekst=4096, bajty_na_element=2, sloty=1)
    assert bajty == 512 * 1024 * 1024
    # 4 równoległe sloty = dokładnie 4x więcej pamięci.
    assert oblicz_kv_cache_bajty(arch, kontekst=4096, bajty_na_element=2, sloty=4) == 4 * bajty


def test_prefill_vs_decode_skalowanie() -> None:
    krotki = oszacuj_prefill_i_decode(8.0, 2.0, 1024, 128 * 1024**2, 150.0, 900.0)
    dlugi = oszacuj_prefill_i_decode(8.0, 2.0, 8192, 1024 * 1024**2, 150.0, 900.0)
    # 8x dłuższy prompt -> 8x dłuższy prefill (TTFT).
    assert dlugi.ttft_ms == pytest.approx(krotki.ttft_ms * 8.0, rel=1e-6)
    # Większy KV Cache spowalnia również fazę decode.
    assert dlugi.itl_ms > krotki.itl_ms
    assert dlugi.decode_tok_na_s < krotki.decode_tok_na_s
```

</details>

Uruchomienie weryfikacji z katalogu `03-fundamenty-llm-dla-ai-engineera/code/02-tokeny-attention-kv/` (wewnątrz `nix-shell ../../shell.nix`):

```bash
uv sync && uv run ruff check . && uv run mypy . && uv run pytest -v
uv run python mechanizmy_transformera.py
```

Prawdziwe wyjście z uruchomienia:

```text
=== 1. MiniBPE (korpus anglojęzyczny, 80 połączeń) ===
  EN: 15 tokenów | PL: 57 tokenów | narzut PL: +280.0%

=== 2. KV Cache dla architektury 8B (32 warstwy, GQA 4:1, FP16) ===
  ctx=  4096 (1 slot) ->   512.0 MiB (0.50 GiB)
  ctx= 32768 (1 slot) ->  4096.0 MiB (4.00 GiB)
  ctx=131072 (1 slot) -> 16384.0 MiB (16.00 GiB)

=== 3. Prefill (TTFT) vs Decode (ITL): 8B FP16 na GPU 900 GB/s, 150 TFLOPS ===
  Prompt 8192 tok -> TTFT=873.8 ms | ITL=19.0 ms/tok (52.7 tok/s)
```

## Ćwiczenia

1. **Budżet VRAM dla 32 równoległych użytkowników.** Dla modelu `Klasa-8B` (wagi `14,9 GiB` w `FP16`, `128 KiB/token` w KV Cache) policz ręcznie i zweryfikuj przez `oblicz_kv_cache_bajty`, ile GiB zajmie sam KV Cache, jeśli obsłużysz jednocześnie `32` użytkowników z oknem `8 192` tokenów każdy. Czy cały system zmieści się na jednej karcie GPU `48 GiB`?
2. **Dlaczego maska przyczynowa wpisuje $-\infty$, a nie `0`?** Wyjaśnij, co stałoby się w `self_attention_numpy`, gdyby w górnym trójkącie wpisać `0.0` zamiast `-np.inf` przed wywołaniem `softmax`.
3. **Diagnoza spowolnienia (TTFT vs ITL).** Użytkownicy zgłaszają, że po włączeniu RAG odpowiedź zaczyna się wyświetlać dopiero po `3,5 s` (wcześniej `0,4 s`), ale gdy już ruszy, tekst płynie z niemal identyczną prędkością co wcześniej. Która faza inferencji (Prefill czy Decode) odpowiada za ten objaw i jakie dwie konkretne techniki z dalszych modułów kursu go rozwiążą?

<details><summary>Rozwiązania referencyjne</summary>

1. **Wyliczenie:** 1 użytkownik z oknem `8 192` tokenów zajmuje $8\thinspace 192 \times 128\text{ KiB} = \mathbf{1\text{ GiB}}$. Dla `32` równoległych użytkowników sam KV Cache zajmuje **32 GiB**. Razem z wagami (`14,9 GiB`) daje to `46,9 GiB` — niemal na styk limitu `48 GiB` (bez zapasu na aktywacje i narzut CUDA, co grozi błędem OOM!). Właśnie dlatego w produkcji włącza się kwantyzację wag/KV Cache (FP8) oraz *PagedAttention* w `vLLM` (Moduł 14).
2. **Mechanizm:** ponieważ $e^0 = 1$, wpisanie `0.0` zamiast $-\infty$ nie wyzerowałoby uwagi dla przyszłych tokenów — wręcz przeciwnie, nadałoby im niezerową (często dużą) wagę w `softmax`, łamiąc zasadę przyczynowości modelu *decoder-only*. Dopiero $e^{-\infty} = 0$ daje dokładnie zerową wagę.
3. **Diagnoza:** drastyczny wzrost czasu do pierwszego tokenu (TTFT z `0,4 s` na `3,5 s`) przy niemal niezmienionej płynności streamingu (ITL) to klasyczny objaw ciężkiej fazy **Prefill** (zbyt długi prompt z dokumentami RAG). Dwie najskuteczniejsze techniki: (1) **Context Engineering / Reranking** (Moduły 5–6) — przycięcie kontekstu z np. 30 fragmentów do 5 najlepszych; (2) **Prompt Caching** (Moduł 4) — trzymanie stałego promptu systemowego i definicji narzędzi na samym początku, aby pominąć ich przeliczanie.

</details>

## Ściągawka

| Mechanizm | Co robi | Kluczowy wniosek dla AI Engineera |
| :--- | :--- | :--- |
| **Tokenizacja BPE** | Tnie tekst UTF-8 na podwyrazy i bajty | Polski zużywa 40–90% więcej tokenów niż EN; LLM nie widzi liter |
| **Embedding tokenu vs dokumentu** | Wektor wejściowy słowa vs wektor całego akapitu | Do RAG używasz osobnego modelu embeddingowego (Moduł 6) |
| **Self-Attention + GQA** | Miesza kontekst ($Q, K, V$); współdzieli $K/V$ między głowicami | Długi kontekst rozmywa uwagę (*Lost in the Middle*); GQA tnie KV Cache 4–8× |
| **KV Cache** | Zapamiętuje $K, V$ poprzednich tokenów w VRAM | Wzór: $2 \times L \times H_{kv} \times d \times B \times \text{ctx} \times \text{sloty}$ |
| **Prefill vs Decode** | Prefill = *compute-bound* (TTFT); Decode = *bandwidth-bound* (ITL) | *Prompt Caching* tnie Prefill; *Continuous Batching* i kwantyzacja przyspieszają Decode |

## Podsumowanie

1. Tokenizer BPE zamienia tekst UTF-8 na podwyrazy bez ryzyka błędu `<UNK>`, ale przez dwubajtowe znaki diakrytyczne i dominację angielskiego w treningu polskie teksty wymagają o 40–90% więcej tokenów — co bezpośrednio podnosi koszty API i skraca efektywne okno kontekstowe.
2. Mechanizm *Self-Attention* z maską przyczynową łączy bieżący token z poprzednimi, ale przy bardzo długich oknach rozmywa uwagę (*Lost in the Middle*), a GQA zmniejsza koszt pamięciowy kluczy i wartości kilkukrotnie.
3. Bufor KV Cache rośnie liniowo z długością kontekstu i liczbą równoległych użytkowników (dla 8B `FP16` okno `128k` to `16 GiB` na jednego użytkownika).
4. Faza *Prefill* jest ograniczona mocą obliczeniową GPU (wyznacza TTFT), a faza *Decode* przepustowością pamięci VRAM (wyznacza ITL / `tok/s`) — ten jeden podział tłumaczy sens *Prompt Caching*, *PagedAttention* i *Continuous Batching*.

---

**Poprzednia lekcja:** [1. Czym jest LLM, jak powstaje, bezstanowość API i dlaczego modele halucynują](01-jak-powstaje-llm-bezstanowosc-i-halucynacje.md) · **Następna lekcja:** [3. Generowanie tekstu, sampling, maskowanie logitów, kwantyzacja i granice determinizmu](03-sampling-maskowanie-logitow-kwantyzacja-i-determinizm.md) · [Spis treści modułu](README.md) · [Spis treści serii](../README.md)
