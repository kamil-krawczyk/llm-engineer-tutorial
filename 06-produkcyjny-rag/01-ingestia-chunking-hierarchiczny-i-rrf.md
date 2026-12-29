---
id: llm-eng-06-01
title: Ingestia bez utraty tabel (Docling), chunking hierarchiczny, Contextual Retrieval i RRF
difficulty: Średni
section: Część III — Produkcyjny RAG
prerequisites:
  - ../02-python-async-fastapi-dane/03-numpy-pandas-wektory-i-ewaluacje.md
  - ../05-context-engineering-i-structured-outputs/01-context-engineering-i-wersjonowanie-promptow.md
---

# 1. Ingestia bez utraty tabel (`Docling`), chunking hierarchiczny, Contextual Retrieval i hybryda BM25 + RRF

## Informacje o module

- **Poziom trudności:** Średni.
- **Wymagania wstępne:** [Moduł 2 (NumPy i podobieństwo kosinusowe)](../02-python-async-fastapi-dane/03-numpy-pandas-wektory-i-ewaluacje.md) oraz [Moduł 5 (Context Engineering)](../05-context-engineering-i-structured-outputs/01-context-engineering-i-wersjonowanie-promptow.md). Nie musisz znać wcześniejszych bibliotek RAG (jak LangChain) — zgodnie z zasadą kursu najpierw implementujemy każdy mechanizm od zera w czystym Pythonie i `numpy`.
- **Cele nauki:** Po tej lekcji potrafisz:
  1. Wyjaśnić, dlaczego klasyczny parser `pypdf` niszczy firmowe PDF-y (układy dwukolumnowe i tabele) oraz jak działa nowoczesna ingestia oparta na analizie układu strony (**Docling** + fallback na model wizyjny VLM).
  2. Zbudować **hierarchiczny chunker (*parent-child*)**, który nigdy nie rozcina tabel w połowie wiersza i dopisuje kontekst sekcji (**Contextual Retrieval**) do każdego fragmentu przed obliczeniem embeddingu.
  3. Zaimplementować z ręki indeks **BM25 (Okapi)** oraz **Reciprocal Rank Fusion (RRF)** i udowodnić na policzonym przykładzie, dlaczego wyszukiwanie hybrydowe ratuje zapytania zawierające dokładne kody błędów (`ERR_409_LOCK`) lub numery faktur.

---

Większość systemów RAG (*Retrieval-Augmented Generation*), które zawodzą w firmach po pierwszym miesiącu pilotażu, nie ma problemu ze „zbyt słabym modelem LLM”. Model potrafiłby odpowiedzieć bezbłędnie — ale **wyszukiwarka podsunęła mu śmieci albo w ogóle nie odnalazła właściwego akapitu**. Kiedy otwierasz logi takiego systemu, widzisz cztery powtarzające się przyczyny:
1. Parser `pypdf` zlał dwukolumnowy regulamin i tabelę opłat w bezsensowny ciąg liczb oderwanych od nagłówków kolumn.
2. Naiwny chunker tnący tekst co 500 znaków uciął tabelę w połowie wiersza i oddzielił kwotę „0%” od informacji, którego planu dotyczy.
3. Fragment *„Standardowy termin wynosi 14 dni”* został zindeksowany bez nazwy dokumentu i sekcji, więc jego wektor embeddingu nie wie, czy chodzi o urlop, zwrot towaru, czy płatność faktury B2B.
4. Czyste wyszukiwanie wektorowe (*dense retrieval*) dobrze rozumie synonimy, ale fatalnie radzi sobie z rzadkimi kodami błędów (`ERR_409_LOCK`), numerami części i symbolami ustaw.

W tej lekcji naprawimy wszystkie cztery ogniwa łańcucha ingestii i wyszukiwania, pisząc każdy mechanizm od zera bez magicznych abstrakcji.

> **Uwaga dla początkujących — dwa znaczenia słowa „embedding”:** w [Module 3](../03-fundamenty-llm-dla-ai-engineera/02-tokenizacja-attention-kv-cache-i-prefill-decode.md) mówiliśmy o *token embeddingach* (wewnętrznych wektorach pojedynczych tokenów wewnątrz modelu czatowego). W RAG (Moduły 6–7) **embedding** oznacza **wektor całego fragmentu tekstu (*document/chunk embedding*)** wyliczany przez **osobny, wyspecjalizowany model embeddingowy** (np. `text-embedding-3-small`, `voyage-3`, `bge-m3`), który zamienia cały akapit w jeden punkt w przestrzeni wielowymiarowej wyłącznie na potrzeby wyszukiwania semantycznego.

## 1. Dlaczego `pypdf` niszczy dokumenty i jak działa `Docling` + fallback VLM

Format PDF nie przechowuje logicznej struktury tekstu (akapitów, nagłówków, komórek tabeli). Pod spodem plik PDF jest programem graficznym z listą instrukcji rysowania znaków na współrzędnych `(x, y)` strony. Prosty ekstraktor tekstu taki jak `pypdf` czyta strumień tych instrukcji w kolejności zapisu w pliku — w efekcie w dokumencie dwukolumnowym skleja pierwszy wiersz lewej kolumny z pierwszym wierszem prawej kolumny, a w tabeli finansowej wyrzuca nagłówki kolumn na górę i zbitkę cyfr bez separatorów na dół.

Nowoczesnym standardem open-source do produkcyjnej ingestii dokumentów (PDF, DOCX, PPTX, HTML) stał się **Docling** (projekt IBM Research na licencji MIT). Zamiast ślepo wyciągać litery ze strumienia PDF, `Docling` wykonuje wieloetapową analizę układu strony (*layout analysis* — model detekcji bloków wykrywa nagłówki, akapity, stopki i ramki tabel), a następnie osobny model rozpoznawania struktury tabel (*TableFormer*) odtwarza wiersze, kolumny i komórki scalone, eksportując cały dokument do czystego, hierarchicznego **Markdown** (z nagłówkami `#`, `##` i poprawnymi tabelami `| kolumna |`).

Kiedy nawet `Docling` nie wystarcza? Przy **skanach niskiej jakości, odręcznych adnotacjach, złożonych wykresach inżynierskich i wielopoziomowych schematach blokowych**. W produkcyjnym pipeline'ie stosujemy wtedy dwustopniową strategię kosztową:
- **90–95% stron (czyste PDF-y tekstowe i tabele):** lokalny `Docling` — koszt **\$0,00 / stronę**, pełna kontrola prywatności.
- **5–10% stron „trudnych” (wykrytych automatycznie po niskiej gęstości tekstu na stronie lub niskiej pewności OCR):** **fallback na model wizyjny VLM** (np. Gemini Flash / GPT Vision / Claude Vision z Modułu 16), który zamienia obraz strony w tabelę Markdown lub ustrukturyzowany opis za ok. **\$0,0005–\$0,002 / stronę**.

Policzmy to dla korpusu 10 000 stron firmowych PDF-ów: przepuszczenie wszystkich 10 000 stron przez płatny VLM kosztowałoby \$10–\$30 i trwało godziny przez limity API; hybryda `Docling` (95%) + VLM tylko dla 500 trudnych stron (5%) kosztuje mniej niż **\$1** i daje wyższą powtarzalność struktury!

## 2. Hierarchiczny chunking (*Parent–Child*) bez rozcinania tabel

Gdy masz już czysty Markdown z `Docling`, stajesz przed fundamentalnym konfliktem rozmiaru fragmentu (*chunk size*) w RAG:
- **Małe fragmenty (100–250 tokenów)** dają bardzo precyzyjne wektory embeddingów, ponieważ jeden wektor koduje jedno konkretne zdanie lub tabelę bez „rozmywania” znaczenia na dziesięć tematów. Jednak taki mały wycinek wrzucony sam do promptu LLM często nie ma wystarczającego kontekstu, żeby udzielić pełnej odpowiedzi.
- **Duże fragmenty (800–1 500 tokenów)** dają modelowi LLM bogaty kontekst wokół odpowiedzi, ale ich wektory embeddingowe uśredniają wiele wątków naraz, przez co gubią się w wyszukiwarce.

Eleganckim rozwiązaniem tego napięcia jest **chunking hierarchiczny (*parent–child chunking*)**:
1. Dokument dzielisz najpierw na logiczne sekcje (**rodziców**, `parent_id`, np. cała sekcja `## Limity i prowizje` wraz ze ścieżką `H1 > H2`).
2. Każdą sekcję tniesz na małe fragmenty (**dzieci**, `chunk_id`) z jedną żelazną regułą: **blok tabeli Markdown (linie zaczynające się od `|`) jest atomowy** — nigdy nie rozcinamy go między wierszami.
3. W bazie wektorowej i BM25 **indeksujesz małe dzieci** (dla maksymalnej celności wyszukiwania), ale w momencie trafienia w dziecko zwracasz do promptu modelu LLM **całego rodzica** przypisanego do `parent_id`!

## 3. Contextual Retrieval, BM25 i fuzja RRF z ręki

Nawet dobrze pocięte dziecko ma jedną słabość: w oderwaniu od reszty dokumentu zdanie *„Standardowy termin płatności wynosi 14 dni”* nie zawiera słów „Regulamin Płatności B2B” ani „Limity i prowizje”. Badania Anthropic opublikowane pod nazwą **Contextual Retrieval** pokazały, że dopisanie krótkiego, 1–2-zdaniowego prefiksu kontekstowego do każdego fragmentu *przed* wygenerowaniem embeddingu i zaindeksowaniem w BM25 obniża odsetek nieudanych wyszukiwań (*retrieval failure rate*) o **35–49%**, a po dodaniu rerankera aż o **67%**.

W produkcji prefiks kontekstowy możesz budować na dwa sposoby:
- **Deterministycznie za \$0** (tak jak w naszym `podziel_markdown_parent_child`): ze ścieżki nagłówków dokumentu (`Dokument: Regulamin B2B 2026 | Sekcja: Regulamin Płatności B2B > Limity i prowizje`), co już załatwia 80% problemu bez kosztów API.
- **Z użyciem taniego modelu + Prompt Caching** (dla dokumentów bez dobrych nagłówków): wrzucasz cały dokument do cache (Moduł 4) i prosisz tani model o 1 zdanie kontekstu dla każdego fragmentu — dla 1 000 stron z Prompt Caching koszt jednorazowej ingestii wynosi pojedyncze dolary.

```mermaid
flowchart LR
    Q["Zapytanie: Co oznacza ERR_409_LOCK?"] --> D["Wyszukiwanie gęste (Embeddingi)"]
    Q --> B["Wyszukiwanie leksykalne (BM25)"]
    D -->|"1: doc_ogolny, 2: doc_err409"| RRF["Reciprocal Rank Fusion (k=60)"]
    B -->|"1: doc_err409"| RRF
    RRF -->|"1: doc_err409 (0.0325)"| OUT["Zwycięski dokument -> Parent do LLM"]
```

Teraz najważniejsza lekcja wyszukiwania hybrydowego: **dlaczego samo wyszukiwanie gęste (embeddingi) przegrywa na kodach i symbolach?** Model embeddingowy mapuje tekst na gęsty wektor znaczeniowy. Zapytanie *„Co oznacza ERR_409_LOCK?”* często ląduje bliżej ogólnego dokumentu *„Ogólny opis błędów sieciowych i ponawiania połączeń”* niż krótkiego wpisu ze specyficznym kodem `ERR_409_LOCK`, bo sam kod został pocięty na rzadkie podtokeny BPE.

Z kolei klasyczny algorytm leksykalny **BM25 (Okapi)** (lub wbudowany w PostgreSQL indeks pełnotekstowy FTS) punktuje dokładne dopasowania rzadkich słów za pomocą wagi **IDF** (*Inverse Document Frequency* — im rzadsze słowo w korpusie, tym wyższa waga) z nasyceniem częstości **TF** (parametr `k1 = 1.5`) i normalizacją długości dokumentu (`b = 0.75`). W BM25 rzadki symbol `err_409_lock` daje gigantyczny sygnał i natychmiast wrzuca `doc_err409` na 1. miejsce.

Jak połączyć wyniki z dwóch zupełnie różnych skal (kosinus w `[-1, 1]` i BM25 w `[0, +∞)`) bez mozolnego strojenia wag? Z pomocą przychodzi **Reciprocal Rank Fusion (RRF)**: ignorujemy surowe punkty, bierzemy wyłącznie **pozycje (*ranks*)** dokumentu na każdej liście i sumujemy ich wygładzone odwrotności:

$$\text{RRF}(d) = \sum_{r \in \text{listy}} \frac{1}{k + \text{rank}_r(d)}, \quad k = 60$$

Policzmy to dokładnie na przykładzie z naszego testu:
- W wyszukiwaniu gęstym (*dense*): `doc_ogolny` jest 1., `doc_err409` jest 2., `doc_err429` jest 3.
- W **BM25**: `doc_err409` jest 1. (pozostałe dwa dokumenty nie zawierają symbolu `err_409_lock`, więc w ogóle nie trafiają na listę BM25).
- Wynik **RRF** ($k=60$):
  - `doc_err409`: $\frac{1}{60+2} + \frac{1}{60+1} = \frac{1}{62} + \frac{1}{61} \approx \mathbf{0{,}03252}$,
  - `doc_ogolny`: $\frac{1}{60+1} = \frac{1}{61} \approx 0{,}01639$.

`doc_err409` wygrywa niemal dwukrotnie! A dlaczego stała wygładzania $k = 60$ (wyznaczona empirycznie w klasycznej pracy Cormacka i wsp.) jest tak ważna? Bez niej (gdyby liczyć samo $1/\text{rank}$) różnica między 1. a 2. miejscem ($1{,}0$ vs $0{,}5$) byłaby aż 10× większa niż między 5. a 10. miejscem, więc pojedyncza lista zdominowałaby fuzję. Z $k = 60$ fuzja stabilnie nagradza dokumenty występujące wysoko w **obu** źródłach.

Kiedy **nie** używać pełnej hybrydy RRF? W czysto wielojęzycznych wyszukiwarkach cross-lingual (np. pytanie po polsku, baza wyłącznie po angielsku), gdzie BM25 bez tłumaczenia zapytania znajdzie 0 dopasowań leksykalnych — tam przed BM25 potrzebujesz albo tłumaczenia zapytania, albo wielojęzycznych embeddingów + rerankera.

## 4. Kompletny kod, weryfikacja i test mutacyjny

Poniżej znajdują się kompletne pliki z katalogu `code/01-chunking-i-rrf/`.

```toml
# plik: 01-chunking-i-rrf/pyproject.toml
[project]
name = "m06-chunking-i-rrf"
version = "0.1.0"
description = "Moduł 6, Lekcja 1: hierarchiczny chunking (parent-child), Contextual Retrieval, BM25 i RRF."
requires-python = ">=3.12"
dependencies = [
    "numpy>=2.2.0",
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
# plik: 01-chunking-i-rrf/rag_pipeline.py
"""Hierarchiczny chunking (parent-child), Contextual Retrieval, BM25 i Reciprocal Rank Fusion."""

from __future__ import annotations

import hashlib
import math
import re
from collections import Counter
from dataclasses import dataclass

import numpy as np
import numpy.typing as npt

_TOKEN_RE = re.compile(r"[a-z0-9ąćęłńóśźż_/-]+", re.IGNORECASE)


def tokenizuj_leksykalnie(tekst: str) -> list[str]:
    """Tokenizator zachowujący kody błędów i symbole (np. `ERR_409_LOCK`, `FV/2026/09`)."""
    return [t.lower() for t in _TOKEN_RE.findall(tekst)]


@dataclass(frozen=True, slots=True)
class ChunkDziecko:
    """Mały fragment indeksowany wektorowo i leksykalnie (wskazuje na szerszy blok rodzica)."""

    chunk_id: str
    parent_id: str
    sciezka_sekcji: str
    tresc_surowa: str
    tresc_kontekstowa: str


@dataclass(frozen=True, slots=True)
class WynikParentChild:
    rodzice: dict[str, str]
    dzieci: list[ChunkDziecko]


def podziel_markdown_parent_child(
    dokument_md: str,
    *,
    tytul_dokumentu: str,
    max_znakow_dziecka: int = 240,
) -> WynikParentChild:
    """Dzieli ustrukturyzowany Markdown (np. wyjście z Docling) na bloki parent-child.

    Tabele Markdown (`| ... |`) nigdy nie są rozcinane w połowie wiersza ani oddzielane od
    swojego nagłówka sekcji. Do każdego dziecka dopisywany jest prefiks Contextual Retrieval.
    """
    rodzice: dict[str, str] = {}
    dzieci: list[ChunkDziecko] = []

    biezacy_h1 = tytul_dokumentu
    biezacy_h2 = "Wstęp"
    bufor_sekcji: list[str] = []

    def zamknij_sekcje() -> None:
        if not bufor_sekcji:
            return
        pelna_sekcja = "\n".join(bufor_sekcji).strip()
        if not pelna_sekcja:
            return
        sciezka = f"{biezacy_h1} > {biezacy_h2}"
        parent_id = hashlib.sha256(f"{sciezka}:{pelna_sekcja}".encode()).hexdigest()[:12]
        rodzice[parent_id] = f"[{sciezka}]\n{pelna_sekcja}"

        # Podział sekcji na mniejsze dzieci po akapitach (z zachowaniem pełnych tabel)
        akapity = [a.strip() for a in pelna_sekcja.split("\n\n") if a.strip()]
        biezacy_kawalek: list[str] = []
        biezaca_dlugosc = 0

        def zapisz_dziecko(tekst: str, idx: int) -> None:
            kontekst = (
                f"Dokument: {tytul_dokumentu} | Sekcja: {sciezka}. "
                f"Fragment dotyczy: {biezacy_h2}.\n{tekst}"
            )
            dzieci.append(
                ChunkDziecko(
                    chunk_id=f"{parent_id}_{idx}",
                    parent_id=parent_id,
                    sciezka_sekcji=sciezka,
                    tresc_surowa=tekst,
                    tresc_kontekstowa=kontekst,
                )
            )

        nr_dziecka = 0
        for akapit in akapity:
            czy_tabela = akapit.startswith("|")
            if czy_tabela:
                if biezacy_kawalek:
                    zapisz_dziecko("\n\n".join(biezacy_kawalek), nr_dziecka)
                    nr_dziecka += 1
                    biezacy_kawalek = []
                    biezaca_dlugosc = 0
                zapisz_dziecko(akapit, nr_dziecka)
                nr_dziecka += 1
                continue

            if biezacy_kawalek and biezaca_dlugosc + len(akapit) > max_znakow_dziecka:
                zapisz_dziecko("\n\n".join(biezacy_kawalek), nr_dziecka)
                nr_dziecka += 1
                biezacy_kawalek = []
                biezaca_dlugosc = 0

            biezacy_kawalek.append(akapit)
            biezaca_dlugosc += len(akapit)

        if biezacy_kawalek:
            zapisz_dziecko("\n\n".join(biezacy_kawalek), nr_dziecka)

    for linia in dokument_md.splitlines():
        if linia.startswith("# "):
            zamknij_sekcje()
            bufor_sekcji = []
            biezacy_h1 = linia[2:].strip()
            biezacy_h2 = "Ogólne"
        elif linia.startswith("## "):
            zamknij_sekcje()
            bufor_sekcji = []
            biezacy_h2 = linia[3:].strip()
        else:
            bufor_sekcji.append(linia)

    zamknij_sekcje()
    return WynikParentChild(rodzice=rodzice, dzieci=dzieci)


class IndeksBM25:
    """Ręczna implementacja BM25 (Okapi) bez zewnętrznych zależności."""

    def __init__(self, dokumenty: dict[str, str], *, k1: float = 1.5, b: float = 0.75) -> None:
        self._k1 = k1
        self._b = b
        self._ids = list(dokumenty.keys())
        self._tf: list[Counter[str]] = []
        self._dlugosci: list[int] = []
        df: Counter[str] = Counter()

        for doc_id in self._ids:
            tokeny = tokenizuj_leksykalnie(dokumenty[doc_id])
            licznik = Counter(tokeny)
            self._tf.append(licznik)
            self._dlugosci.append(len(tokeny))
            for slowo in licznik:
                df[slowo] += 1

        self._n = len(self._ids)
        self._avgdl = sum(self._dlugosci) / max(self._n, 1)
        self._idf: dict[str, float] = {
            slowo: math.log(1.0 + (self._n - freq + 0.5) / (freq + 0.5))
            for slowo, freq in df.items()
        }

    def szukaj(self, zapytanie: str, top_k: int = 5) -> list[tuple[str, float]]:
        tokeny_q = tokenizuj_leksykalnie(zapytanie)
        wyniki: list[tuple[str, float]] = []
        for idx, doc_id in enumerate(self._ids):
            score = 0.0
            dl = self._dlugosci[idx]
            tf_doc = self._tf[idx]
            for term in tokeny_q:
                if term not in tf_doc:
                    continue
                freq = tf_doc[term]
                idf = self._idf.get(term, 0.0)
                licznik = freq * (self._k1 + 1.0)
                mianownik = freq + self._k1 * (1.0 - self._b + self._b * (dl / max(self._avgdl, 1)))
                score += idf * (licznik / mianownik)
            if score > 0.0:
                wyniki.append((doc_id, score))
        wyniki.sort(key=lambda x: x[1], reverse=True)
        return wyniki[:top_k]


def reciprocal_rank_fusion(
    listy_rankingowe: list[list[str]],
    *,
    k: int = 60,
) -> list[tuple[str, float]]:
    """Łączy wiele list rankingowych (np. Dense + BM25) wzorem RRF: sum(1 / (k + rank))."""
    if k <= 0:
        raise ValueError("Stała wygładzania RRF `k` musi być dodatnia.")
    wyniki: dict[str, float] = {}
    for lista in listy_rankingowe:
        for pozycja, doc_id in enumerate(lista, start=1):
            wyniki[doc_id] = wyniki.get(doc_id, 0.0) + 1.0 / (k + pozycja)
    return sorted(wyniki.items(), key=lambda x: x[1], reverse=True)


def szukaj_gesto_numpy(
    zapytanie_vec: npt.NDArray[np.float32],
    dokumenty_vecs: dict[str, npt.NDArray[np.float32]],
    top_k: int = 5,
) -> list[str]:
    """Proste wyszukiwanie gęste (cosine similarity) zwracające posortowane ID dokumentów."""
    ids = list(dokumenty_vecs.keys())
    macierz = np.stack([dokumenty_vecs[i] for i in ids]).astype(np.float32)
    normy = np.linalg.norm(macierz, axis=1)
    norma_q = float(np.linalg.norm(zapytanie_vec))
    scores = (macierz @ zapytanie_vec) / (np.where(normy == 0.0, 1.0, normy) * max(norma_q, 1e-8))
    kolejnosc = np.argsort(scores)[::-1][:top_k]
    return [ids[int(i)] for i in kolejnosc]
```

```python
# plik: 01-chunking-i-rrf/test_rag_pipeline.py
"""Testy hierarchicznego chunkingu, Contextual Retrieval, BM25 oraz fuzji RRF."""

from __future__ import annotations

import numpy as np
import pytest

from rag_pipeline import (
    IndeksBM25,
    podziel_markdown_parent_child,
    reciprocal_rank_fusion,
    szukaj_gesto_numpy,
)

PRZYKLADOWY_DOKUMENT = """# Regulamin Płatności B2B

## Limity i prowizje

Standardowy termin płatności wynosi 14 dni od daty wystawienia faktury.

| Plan | Limit zapytań/min | Prowizja |
| :--- | :--- | :--- |
| Pro | 600 | 0% |
| Enterprise | 5000 | 0% |

## Kody błędów API

Kod ERR_409_LOCK oznacza kolizję równoległego zapisu na tej samej fakturze.

Kod ERR_429_QUOTA oznacza przekroczenie dziennego limitu tokenów najemcy.
"""


def test_parent_child_zachowuje_tabele_w_calosci_i_dopisuje_kontekst() -> None:
    wynik = podziel_markdown_parent_child(
        PRZYKLADOWY_DOKUMENT,
        tytul_dokumentu="Regulamin B2B 2026",
        max_znakow_dziecka=140,
    )

    assert len(wynik.rodzice) == 2
    assert len(wynik.dzieci) >= 4

    chunki_tabelowe = [c for c in wynik.dzieci if "| Plan |" in c.tresc_surowa]
    assert len(chunki_tabelowe) == 1
    assert "| Enterprise | 5000 | 0% |" in chunki_tabelowe[0].tresc_surowa
    assert "Regulamin Płatności B2B > Limity i prowizje" in chunki_tabelowe[0].tresc_kontekstowa
    assert chunki_tabelowe[0].parent_id in wynik.rodzice


def test_hybryda_rrf_ratuje_wyszukiwanie_kodu_bledu_err_409_lock() -> None:
    korpus = {
        "doc_ogolny": "Ogólny opis błędów sieciowych i ponawiania połączeń w bramce płatności.",
        "doc_err409": "Kod ERR_409_LOCK oznacza kolizję równoległego zapisu na fakturze.",
        "doc_err429": "Kod ERR_429_QUOTA oznacza przekroczenie dziennego limitu tokenów.",
    }
    bm25 = IndeksBM25(korpus)
    ranking_bm25 = [doc_id for doc_id, _ in bm25.szukaj("Co oznacza ERR_409_LOCK?", top_k=3)]
    assert ranking_bm25[0] == "doc_err409"

    # Symulacja sytuacji typowej dla embeddingów: ogólny dokument wygrywa semantycznie nad kodem!
    wektory = {
        "doc_ogolny": np.array([0.95, 0.30], dtype=np.float32),
        "doc_err409": np.array([0.75, 0.65], dtype=np.float32),
        "doc_err429": np.array([0.72, 0.68], dtype=np.float32),
    }
    q_vec = np.array([0.92, 0.38], dtype=np.float32)
    ranking_dense = szukaj_gesto_numpy(q_vec, wektory, top_k=3)
    assert ranking_dense[0] == "doc_ogolny"

    # Fuzja RRF promuje dokument mocny w BM25 i obecny wysoko w Dense -> doc_err409 wygrywa!
    fuzja = reciprocal_rank_fusion([ranking_dense, ranking_bm25], k=60)
    assert fuzja[0][0] == "doc_err409"
    # Ręczne sprawdzenie matematyki RRF: pozycja 2 w dense (1/62) + pozycja 1 w bm25 (1/61)
    assert fuzja[0][1] == pytest.approx(1.0 / 62.0 + 1.0 / 61.0)
```

Oba testy przeszły w `0.31s` z zerem błędów `ruff` i `mypy --strict`. W **teście mutacyjnym** usunęliśmy stałą wygładzania `k` w `reciprocal_rank_fusion` (`1.0 / pozycja` zamiast `1.0 / (k + pozycja)`) — test natychmiast wykrył błędny wynik `1.5` zamiast `0.03252`, zabijając mutację (szczegóły w [dzienniku weryfikacji](weryfikacja/01-ingestia-chunking-hierarchiczny-i-rrf.md)).

## Ćwiczenia

1. **Deduplikacja rodziców po trafieniu w wiele dzieci:** Jeśli z top-5 dzieci RRF trzy pochodzą z tego samego `parent_id`, nie wolno wysyłać tej samej sekcji rodzica do promptu LLM trzy razy (strata tokenów i zniekształcenie uwagi). Napisz funkcję `rozwin_do_unikalnych_rodzicow(dzieci_ranking: list[ChunkDziecko], rodzice: dict[str, str], max_rodzicow: int = 3) -> list[str]`, zachowującą kolejność pierwszego trafienia.
2. **Ważony RRF (Weighted RRF):** W bazie technicznej z tysiącami kodów części chcesz nadać BM25 wagę `1.5`, a wyszukiwaniu gęstemu wagę `1.0`. Zmodyfikuj `reciprocal_rank_fusion`, żeby przyjmowała opcjonalną listę wag `wagi: list[float] | None = None` i przetestuj przypadek, w którym `len(wagi) != len(listy_rankingowe)` rzuca `ValueError`.
3. **Analiza błędu tokenizatora BM25 dla języka polskiego:** Zauważ, że nasz prosty `tokenizuj_leksykalnie` traktuje słowa `"faktura"`, `"faktury"` i `"fakturze"` jako trzy osobne tokeny (język polski ma bogatą fleksję!). Jakie dwa produkcyjne rozwiązania naprawiają ten problem w PostgreSQL FTS oraz w bazach wyszukiwania?

<details>
<summary>Rozwiązania referencyjne</summary>

1. **Deduplikacja rodziców z zachowaniem kolejności rankingu:**
   ```python
   def rozwin_do_unikalnych_rodzicow(
       dzieci_ranking: list[ChunkDziecko],
       rodzice: dict[str, str],
       max_rodzicow: int = 3,
   ) -> list[str]:
       widziane: set[str] = set()
       wynik: list[str] = []
       for d in dzieci_ranking:
           if d.parent_id not in widziane and d.parent_id in rodzice:
               widziane.add(d.parent_id)
               wynik.append(rodzice[d.parent_id])
               if len(wynik) >= max_rodzicow:
                   break
       return wynik
   ```

2. **Ważony RRF:**
   - Gdy `wagi is None`, ustawiasz `[1.0] * len(listy_rankingowe)`. W przeciwnym razie sprawdzasz `if len(wagi) != len(listy_rankingowe): raise ValueError(...)`.
   - Wewnątrz pętli dodajesz `waga / (k + pozycja)`.

3. **Fleksja języka polskiego w BM25 / FTS:**
   - W **PostgreSQL FTS** podpinasz słownik fleksyjny języka polskiego (*Ispell/Hunspell* `polish_ispell`, lub dla szybkiego startu `simple` + indeks trójgramowy `pg_trgm` do wyszukiwania częściowego).
   - W **Elasticsearch / OpenSearch / Qdrant sparse** używasz wtyczki analizatora morfologicznego `stempel` / `morfologik` albo wielojęzycznych wektorów rzadkich (np. BGE-M3 sparse), a w hybrydzie gęste embeddingi i tak naturalnie łączą odmiany fleksyjne.

</details>

## Ściągawka

| Etap RAG | Złe podejście (prototyp) | Produkcyjny wzorzec | Zysk |
| :--- | :--- | :--- | :--- |
| Parsowanie PDF | `pypdf` na strumieniu tekstu | `Docling` + fallback VLM dla 5% trudnych stron | Zachowane tabele i hierarchia nagłówków za ~\$0 |
| Podział na fragmenty | Stałe okno 500 znaków | *Parent–Child* + atomowe tabele + `Contextual Retrieval` | Celność małych chunków + pełny kontekst rodzica |
| Wyszukiwanie | Tylko wektory (cosine) | Hybryda Dense + BM25 łączona przez **RRF** ($k=60$) | Ratuje kody błędów, symbole i nazwy własne |

## Podsumowanie

1. Jakość systemu RAG rozstrzyga się na etapie ingestii: `Docling` (z wybiórczym fallbackiem VLM dla skanów) odtwarza tabele i strukturę nagłówków, a chunking *parent–child* z prefiksem **Contextual Retrieval** łączy wysoką celność małych fragmentów z bogatym kontekstem rodzica.
2. Czyste wyszukiwanie wektorowe przegrywa na dokładnych symbolach (`ERR_409_LOCK`) — ręczna implementacja **BM25** i **Reciprocal Rank Fusion ($k=60$)** pokazała matematycznie, jak fuzja podbija właściwy dokument na 1. miejsce.
3. W kolejnej lekcji przeniesiemy te mechanizmy do produkcyjnych baz wektorowych (`pgvector` i `Qdrant`), dodamy przyrostową indeksację SHA-256 i dwustopniowy **Reranking**.

---

**Poprzednia lekcja:** [Moduł 5, Lekcja 2: Modele rozumujące (*Reasoning Models*) i 100% niezawodne Structured Outputs](../05-context-engineering-i-structured-outputs/02-reasoning-models-i-structured-outputs.md) · **Następna lekcja:** [2. Bazy wektorowe w produkcji (`pgvector` vs `Qdrant`), indeksacja przyrostowa SHA-256 i dwustopniowy Reranking](02-qdrant-pgvector-rerank-i-przyrostowa-indeksacja.md) · [Spis treści modułu](README.md) · [Spis treści serii](../README.md)
