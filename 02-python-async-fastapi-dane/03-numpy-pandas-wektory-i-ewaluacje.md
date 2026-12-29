---
id: llm-eng-02-03
title: Matematyka wektorów w NumPy i analiza ewaluacji w Pandas
difficulty: Średni
section: Część I — Wbudowany kurs: Produkcyjny Python dla AI / LLM Engineera
prerequisites:
  - 02-fastapi-sse-i-rozlaczenia.md
---

# 3. Matematyka wektorów w `numpy` (wektoryzacja vs pętla) i analiza ewaluacji w `pandas`

## Informacje o module

- **Poziom trudności:** Średni.
- **Wymagania wstępne:** [Lekcja 2: Produkcyjny serwer `FastAPI`](02-fastapi-sse-i-rozlaczenia.md) oraz podstawy algebry ze szkoły średniej (iloczyn skalarny i długość wektora). Nie musisz znać uczenia maszynowego ani wcześniej pracować z `numpy` lub `pandas`.
- **Cele nauki:** Po tej lekcji potrafisz:
  1. Wyjaśnić, jak tablica `numpy.ndarray` leży w pamięci RAM w porównaniu z listą Pythona `list[float]` oraz dlaczego jedna operacja `@` (BLAS + SIMD) jest na tej maszynie **85,6× szybsza** od pętli w czystym Pythonie.
  2. Zaimplementować z ręki zwektoryzowane **podobieństwo kosinusowe** (*cosine similarity*) z obsługą wektorów zerowych bez generowania `NaN` i wyszukiwanie Top-K — zanim w Module 6 użyjesz `pgvector` i `Qdrant`.
  3. Zbudować kompletny potok analizy wyników ewaluacji w `pandas` + `pyarrow`: wczytanie JSONL, zapis w kolumnowym formacie **Parquet** oraz obliczenie `pass_rate`, `p95_latency_ms` i łącznego kosztu per model.

---

W pracy LLM Engineera nie trenujesz co tydzień własnych sieci neuronowych od zera, więc nie potrzebujesz encyklopedycznej znajomości całej biblioteki `numpy` ani `pandas`. Potrzebujesz natomiast absolutnej biegłości w dwóch obszarach, bez których w produkcji pracujesz po omacku:
1. **Wektory embeddingów (`numpy`):** zanim włączysz `pgvector`, `Qdrant` albo *Semantic Cache* w Redisie, musisz dokładnie rozumieć kształt macierzy `(N, D)`, typ danych `float32`, *broadcasting* i podobieństwo kosinusowe — żeby umieć policzyć zapotrzebowanie na RAM bazy wektorowej i samodzielnie zweryfikować wyniki wyszukiwania.
2. **Analiza ewaluacji i kosztów (`pandas` + Parquet):** gdy w Module 10 uruchomisz 200 testów ewaluacyjnych na trzech modelach (OpenAI, Claude, Gemini), dostaniesz 600–6 000 wierszy JSONL z ocenami, latencją i kosztem. Zamiast przeklikiwać się przez surowe logi, musisz w 10 linijkach kodu policzyć `pass_rate`, percentyl p95 opóźnień i sumę dolarów dla każdego modelu oraz zarchiwizować dane w kompaktowym formacie Parquet.

## 1. Jak działa `ndarray` w pamięci i dlaczego bije pętlę Pythona 85-krotnie

W Module 1 poznaliśmy model pamięci CPythona: zwykła liczba `float` w Pythonie to nie 4 ani 8 bajtów, lecz pełny obiekt `PyFloatObject` na stercie zajmujący **24 bajty**, a lista `list[float]` przechowuje obok niego tablicę 8-bajtowych wskaźników na rozrzucone po stercie obiekty. Dla 5 000 dokumentów po 768 wymiarów ($3\thinspace 840\thinspace 000$ liczb) lista list Pythona:
- zużywa ponad **120 MB RAM** (32 bajty na liczbę + narzut 5 000 obiektów list),
- w każdej iteracji pętli `for` musi odczytać wskaźnik z listy, skoczyć w losowe miejsce pamięci (ciągłe pudła cache L1/L2 procesora!), sprawdzić dynamicznie typ obu obiektów, rozpakować dwie liczby C `double`, pomnożyć je i zaalokować nowy `PyFloatObject` na wynik!

**`numpy.ndarray`** eliminuje ten cały narzut jednym ruchem: alokuje **jeden ciągły blok surowych bajtów w pamięci C** o stałym typie (`dtype=np.float32`, dokładnie 4 bajty na liczbę) i opisie kształtu (`shape=(5000, 768)`). Ta sama macierz 5 000 × 768 w `float32` zajmuje dokładnie:

$$5\thinspace 000 \times 768 \times 4\text{ B} = 15\thinspace 360\thinspace 000\text{ B} \approx 14{,}65\text{ MiB}$$

To od razu daje Ci bezcenny wzór na rozmowy *System Design* (Moduł 18): ile RAM zajmuje milion wektorów embeddingów OpenAI `text-embedding-3-small` o wymiarze $D = 1536$ w `float32`? Dokładnie $10^6 \times 1536 \times 4\text{ B} \approx 6{,}14\text{ GB}$ samych surowych wektorów (plus ~1,5–2× narzut grafu HNSW, czyli ~10–12 GB RAM).

Co jeszcze ważniejsze dla wydajności: operacje takie jak iloczyn macierzy i wektora `dokumenty @ zapytanie` nie wykonują ani jednej instrukcji bajtkodu Pythona na pojedynczym elemencie. `numpy` zwalnia GIL i przekazuje wskaźnik na ciągły bufor C bezpośrednio do zoptymalizowanej biblioteki algebry liniowej **BLAS** (na Apple Silicon jest to sprzętowy **Apple Accelerate / AMX**, na serwerach Linux OpenBLAS/MKL), która wykorzystuje instrukcje wektorowe SIMD i przetwarzanie wielu liczb w jednym cyklu zegara.

W naszym benchmarku z `code/03-numpy-pandas/wektory_i_ewaluacja.py` dla macierzy `5 000 × 768` na Apple M4 Pro zmierzyliśmy oba podejścia na dokładnie tych samych danych (ze sprawdzeniem zgodności `np.allclose` do $10^{-5}$):
- **Czysta pętla Pythona (`podobienstwo_kosinusowe_petla`):** **147,82 ms** na jedno zapytanie.
- **Wektoryzacja `numpy` (`podobienstwo_kosinusowe_numpy`):** **1,73 ms** na jedno zapytanie.
- **Przyspieszenie:** **85,6× szybciej** — i to przy 8-krotnie mniejszym zużyciu pamięci!

## 2. Podobieństwo kosinusowe, *broadcasting* i pułapka dzielenia przez zero (`NaN`)

Zanim w Module 6 oddasz wyszukiwanie semantyczne bazie `pgvector` lub `Qdrant`, zaimplementujmy je z ręki. **Podobieństwo kosinusowe** (ang. *cosine similarity*) między wektorem zapytania $q \in \mathbb{R}^D$ a wektorem dokumentu $d \in \mathbb{R}^D$ mierzy cosinus kąta między nimi — interesuje nas wyłącznie kierunek w przestrzeni znaczeń, a nie długość wektora:

$$\cos(q, d) = \frac{d \cdot q}{\lVert d \rVert_2 \cdot \lVert q \rVert_2} \in [-1, 1]$$

Wartość `1.0` oznacza identyczny kierunek (nawet jeśli wektor dokumentu jest `[2.0, 2.0]`, a zapytanie `[1.0, 1.0]`), `0.0` oznacza brak powiązania (ortogonalność), a `-1.0` przeciwieństwo.

Jak policzyć to jednym wyrażeniem dla wszystkich $N$ dokumentów naraz w `numpy`?
1. `dokumenty @ zapytanie` mnoży macierz kształtu `(N, D)` przez wektor `(D,)`, dając w jednym wywołaniu BLAS wektor iloczynów skalarnych o kształcie `(N,)`.
2. `normy_d = np.linalg.norm(dokumenty, axis=1)` liczy normę euklidesową wzdłuż osi `axis=1` (czyli osobno dla każdego wiersza — każdego dokumentu), dając wektor kształtu `(N,)`.
3. Dzielenie `(dokumenty @ zapytanie) / (bezpieczne_normy * norma_q)` wykorzystuje **broadcasting**: skalar `norma_q` jest automatycznie rozciągany na wszystkie $N$ pozycji bez tworzenia kopii tablicy w pamięci.

Tu kryje się klasyczna pułapka z realnych systemów RAG: co się stanie, jeśli w bazie znajdzie się uszkodzony lub pusty dokument, którego wektor embeddingu jest samymi zerami `[0.0, 0.0, 0.0]`? Jego norma wynosi `0.0`, więc dzielenie `0.0 / 0.0` w IEEE 754 produkuje **`NaN`** (*Not a Number*) oraz ostrzeżenie `RuntimeWarning: invalid value encountered in divide`. A `NaN` w wektorze wyników to cicha katastrofa podczas sortowania `np.argsort(wyniki)[::-1]`: w `numpy` wartości `NaN` lądują na końcu tablicy rosnącej, czyli **po odwróceniu `[::-1]` pusty, uszkodzony dokument wskakuje na 1. miejsce wyników Top-K!**

Dlatego stosujemy dwustopniową ochronę: najpierw `bezpieczne_normy = np.where(normy_d == 0.0, 1.0, normy_d)` zapobiega dzieleniu przez zero (zero `RuntimeWarning`!), a potem `np.where(normy_d == 0.0, 0.0, surowe)` gwarantuje czyste `0.0` dla wektorów zerowych. Co więcej, w `pyproject.toml` włączamy `filterwarnings = ["error::RuntimeWarning"]`, aby każdy błąd numeryczny (dzielenie przez zero, przepełnienie) natychmiast wysadzał testy CI!

Kiedy **nie** używać surowego `numpy` do wyszukiwania RAG? Do ok. **50 000–100 000 dokumentów** siłowe mnożenie macierzy `numpy` w RAM (dokładny *brute-force kNN*, 100% recall) wykonuje się w kilkanaście milisekund i bywa lepsze od stawiania osobnej bazy wektorowej. Powyżej ~200 000 dokumentów albo gdy potrzebujesz trwałości, filtrowania RBAC/ACL i przyrostowych aktualizacji — przechodzisz na indeksy przybliżone HNSW w `pgvector` lub `Qdrant` (Moduły 6–7).

## 3. Analiza ewaluacji w `pandas`: JSONL vs CSV vs Parquet

W codziennej pracy LLM Engineera wyniki eksperymentów ewaluacyjnych najczęściej dopisujesz strumieniowo do pliku **JSONL** (bo każda zakończona próba bezpiecznie ląduje na dysku jako jedna linia — w razie awarii w połowie przebiegu nie tracisz poprzednich wyników). Jednak do archiwizacji, szybkiej analizy trendów w czasie i dzielenia się zbiorami ze współpracownikami znacznie lepszy jest format kolumnowy **Apache Parquet** (obsługiwany w `pandas` przez silnik `pyarrow`):
- zachowuje ścisłe typy danych (`bool`, `float64`, `datetime`, zagnieżdżone listy — w CSV wszystko zamienia się w napisy i psuje przecinki w promptach!),
- dzięki kompresji kolumnowej zajmuje zwykle **4–10× mniej miejsca na dysku** niż JSONL i wczytuje się rząd wielkości szybciej (możesz wczytać tylko dwie kolumny `["model", "cost_usd"]` bez czytania megabajtów kolumny `prompt`).

W funkcji `podsumuj_ewaluacje_i_zapisz_parquet` pokazujemy kanoniczny potok analityczny, który od Modułu 11 stanie się Twoim codziennym narzędziem: wczytanie `pd.read_json(..., lines=True)`, walidacja obecności wymaganych kolumn, konwersja do Parquet oraz agregacja `groupby("model").agg(...)` licząca równocześnie liczbę testów, średni `pass_rate`, 95. percentyl latencji (`p95_latency_ms`) oraz łączny koszt w dolarach.

## 4. Kompletny kod, benchmark i test mutacyjny

Poniżej znajdują się pełne pliki z katalogu `code/03-numpy-pandas/`.

```toml
# plik: 03-numpy-pandas/pyproject.toml
[project]
name = "m02-numpy-pandas"
version = "0.1.0"
description = "Moduł 2, Lekcja 3: wektoryzacja NumPy (cosine similarity) i analiza ewaluacji Pandas."
requires-python = ">=3.12"
dependencies = [
    "numpy>=2.2.0",
    "pandas>=2.2.0",
    "pyarrow>=18.0.0",
]

[dependency-groups]
dev = [
    "mypy>=1.14.0",
    "pandas-stubs>=2.2.0",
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

```python
# plik: 03-numpy-pandas/wektory_i_ewaluacja.py
"""Ręczna matematyka embeddingów w NumPy (wektoryzacja vs pętla) i analiza ewaluacji w Pandas."""

from __future__ import annotations

import math
import time
from pathlib import Path

import numpy as np
import numpy.typing as npt
import pandas as pd

MacierzFloat32 = npt.NDArray[np.float32]
WektorFloat32 = npt.NDArray[np.float32]


def podobienstwo_kosinusowe_petla(
    zapytanie: list[float],
    dokumenty: list[list[float]],
) -> list[float]:
    """Naiwna implementacja w czystej pętli Pythona — punkt odniesienia dla benchmarku."""
    norma_q = math.sqrt(sum(x * x for x in zapytanie))
    if norma_q == 0.0:
        raise ValueError("Wektor zapytania nie może być zerowy.")

    wyniki: list[float] = []
    for doc in dokumenty:
        iloczyn = sum(a * b for a, b in zip(zapytanie, doc, strict=True))
        norma_d = math.sqrt(sum(b * b for b in doc))
        wyniki.append(0.0 if norma_d == 0.0 else iloczyn / (norma_q * norma_d))
    return wyniki


def podobienstwo_kosinusowe_numpy(
    zapytanie: WektorFloat32,
    dokumenty: MacierzFloat32,
) -> WektorFloat32:
    """Zwektoryzowane podobieństwo kosinusowe: jedno mnożenie macierzy (BLAS) + broadcasting."""
    if zapytanie.ndim != 1 or dokumenty.ndim != 2:
        raise ValueError("Wymagane wymiary: zapytanie=(D,), dokumenty=(N, D).")
    if dokumenty.shape[1] != zapytanie.shape[0]:
        raise ValueError("Niezgodny wymiar embeddingu D między zapytaniem a macierzą dokumentów.")

    norma_q = float(np.linalg.norm(zapytanie))
    if norma_q == 0.0:
        raise ValueError("Wektor zapytania nie może być zerowy.")

    normy_d = np.linalg.norm(dokumenty, axis=1)
    bezpieczne_normy = np.where(normy_d == 0.0, 1.0, normy_d)
    surowe: WektorFloat32 = (dokumenty @ zapytanie) / (bezpieczne_normy * norma_q)
    wynik: WektorFloat32 = np.where(normy_d == 0.0, 0.0, surowe).astype(np.float32)
    return wynik


def top_k_indeksy(
    zapytanie: WektorFloat32,
    dokumenty: MacierzFloat32,
    k: int,
) -> list[tuple[int, float]]:
    """Zwraca listę (indeks_dokumentu, wynik_kosinusowy) dla Top-K najbardziej podobnych."""
    if k <= 0:
        raise ValueError("Parametr k musi być dodatni.")
    k_eff = min(k, dokumenty.shape[0])
    wyniki = podobienstwo_kosinusowe_numpy(zapytanie, dokumenty)
    posortowane = np.argsort(wyniki)[::-1][:k_eff]
    return [(int(idx), float(wyniki[idx])) for idx in posortowane]


def podsumuj_ewaluacje_i_zapisz_parquet(
    sciezka_jsonl: Path,
    sciezka_parquet: Path,
) -> pd.DataFrame:
    """Wczytuje wyniki ewaluacji z JSONL, zapisuje jako Parquet i liczy agregacje per model."""
    df = pd.read_json(sciezka_jsonl, lines=True)
    wymagane = {"model", "passed", "latency_ms", "cost_usd"}
    brakujace = wymagane - set(df.columns)
    if brakujace:
        raise ValueError(f"Brak wymaganych kolumn w pliku ewaluacji: {sorted(brakujace)}")

    sciezka_parquet.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(sciezka_parquet, index=False)

    wczytany = pd.read_parquet(sciezka_parquet)
    podsumowanie = (
        wczytany.groupby("model", as_index=False)
        .agg(
            liczba_testow=("passed", "count"),
            pass_rate=("passed", "mean"),
            p95_latency_ms=("latency_ms", lambda s: float(np.percentile(s, 95))),
            laczny_koszt_usd=("cost_usd", "sum"),
        )
        .sort_values("pass_rate", ascending=False)
        .reset_index(drop=True)
    )
    return podsumowanie


def benchmark_petla_vs_numpy(n_dokumentow: int = 5_000, wymiar: int = 768) -> tuple[float, float]:
    """Porównuje czas wyszukiwania kosinusowego: czysta pętla Pythona vs zwektoryzowany NumPy."""
    rng = np.random.default_rng(42)
    dokumenty_np = rng.standard_normal((n_dokumentow, wymiar), dtype=np.float32)
    zapytanie_np = rng.standard_normal(wymiar, dtype=np.float32)

    dokumenty_list: list[list[float]] = dokumenty_np.tolist()
    zapytanie_list: list[float] = zapytanie_np.tolist()

    t0 = time.perf_counter()
    wynik_petla = podobienstwo_kosinusowe_petla(zapytanie_list, dokumenty_list)
    czas_petla_ms = (time.perf_counter() - t0) * 1000.0

    t1 = time.perf_counter()
    wynik_np = podobienstwo_kosinusowe_numpy(zapytanie_np, dokumenty_np)
    czas_np_ms = (time.perf_counter() - t1) * 1000.0

    assert np.allclose(wynik_petla, wynik_np, atol=1e-5)
    return czas_petla_ms, czas_np_ms


if __name__ == "__main__":
    petla_ms, np_ms = benchmark_petla_vs_numpy(n_dokumentow=5_000, wymiar=768)
    print(f"Czysta pętla Pythona (5000 x 768): {petla_ms:.2f} ms")
    print(f"Wektoryzacja NumPy   (5000 x 768): {np_ms:.2f} ms")
    print(f"Przyspieszenie NumPy:              {petla_ms / max(np_ms, 1e-6):.1f}x")
```

```python
# plik: 03-numpy-pandas/test_wektory_i_ewaluacja.py
"""Testy zgodności matematycznej NumPy vs pętla, Top-K oraz potoku Pandas/Parquet."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from wektory_i_ewaluacja import (
    podobienstwo_kosinusowe_numpy,
    podobienstwo_kosinusowe_petla,
    podsumuj_ewaluacje_i_zapisz_parquet,
    top_k_indeksy,
)


def test_numpy_zgodny_z_petla_i_obsluguje_wektor_zerowy() -> None:
    zapytanie = np.array([1.0, 0.0, 0.0], dtype=np.float32)
    dokumenty = np.array(
        [
            [1.0, 0.0, 0.0],  # identyczny -> 1.0
            [0.0, 1.0, 0.0],  # ortogonalny -> 0.0
            [-1.0, 0.0, 0.0],  # przeciwny -> -1.0
            [0.0, 0.0, 0.0],  # pusty wektor -> bezpieczne 0.0 zamiast NaN
        ],
        dtype=np.float32,
    )

    wynik_np = podobienstwo_kosinusowe_numpy(zapytanie, dokumenty)
    wynik_petla = podobienstwo_kosinusowe_petla(zapytanie.tolist(), dokumenty.tolist())

    assert np.allclose(wynik_np, [1.0, 0.0, -1.0, 0.0], atol=1e-6)
    assert np.allclose(wynik_np, wynik_petla, atol=1e-6)
    assert not np.isnan(wynik_np).any()


def test_top_k_zwraca_posortowane_najlepsze_dopasowania() -> None:
    zapytanie = np.array([1.0, 1.0], dtype=np.float32)
    dokumenty = np.array(
        [
            [-1.0, -1.0],  # idx 0: -1.0
            [2.0, 2.0],  # idx 1: 1.0 (dłuższy wektor, ale ten sam kierunek!)
            [1.0, 0.0],  # idx 2: ~0.7071
        ],
        dtype=np.float32,
    )
    najlepsze = top_k_indeksy(zapytanie, dokumenty, k=2)
    assert [idx for idx, _ in najlepsze] == [1, 2]
    assert najlepsze[0][1] == pytest.approx(1.0, abs=1e-5)
    assert najlepsze[1][1] == pytest.approx(0.707106, abs=1e-4)


def test_podsumowanie_ewaluacji_z_jsonl_do_parquet(tmp_path: Path) -> None:
    jsonl_path = tmp_path / "evals.jsonl"
    parquet_path = tmp_path / "out" / "evals.parquet"
    wiersze = [
        {"model": "claude-sonnet", "passed": True, "latency_ms": 420.0, "cost_usd": 0.012},
        {"model": "claude-sonnet", "passed": True, "latency_ms": 580.0, "cost_usd": 0.015},
        {"model": "gpt-mini", "passed": True, "latency_ms": 180.0, "cost_usd": 0.002},
        {"model": "gpt-mini", "passed": False, "latency_ms": 240.0, "cost_usd": 0.002},
    ]
    jsonl_path.write_text("\n".join(json.dumps(w) for w in wiersze) + "\n", encoding="utf-8")

    raport = podsumuj_ewaluacje_i_zapisz_parquet(jsonl_path, parquet_path)

    assert parquet_path.exists()
    assert list(raport["model"]) == ["claude-sonnet", "gpt-mini"]
    pass_rates = [float(x) for x in raport["pass_rate"].tolist()]
    koszty = [float(x) for x in raport["laczny_koszt_usd"].tolist()]
    assert pass_rates[0] == pytest.approx(1.0)
    assert pass_rates[1] == pytest.approx(0.5)
    assert koszty[0] == pytest.approx(0.027)
```

Uruchomienie testów i benchmarku w `02-python-async-fastapi-dane/code/03-numpy-pandas`:

```bash
cd 02-python-async-fastapi-dane/code/03-numpy-pandas
uv sync
uv run ruff check .
uv run mypy .
uv run pytest -v
uv run python wektory_i_ewaluacja.py
```

Prawdziwe wyjście z pomiaru:

```text
Czysta pętla Pythona (5000 x 768): 147.82 ms
Wektoryzacja NumPy   (5000 x 768): 1.73 ms
Przyspieszenie NumPy:              85.6x
```

W **teście mutacyjnym** usunęliśmy zabezpieczenie `np.where(normy_d == 0.0, 1.0, normy_d)` (zostawiając `bezpieczne_normy = normy_d`). Dzięki wpisowi `filterwarnings = ["error::RuntimeWarning"]` w `pyproject.toml` test `test_numpy_zgodny_z_petla_i_obsluguje_wektor_zerowy` natychmiast padł na dzieleniu przez zero (`RuntimeWarning: invalid value encountered in divide`), zabijając mutację (szczegóły w [dzienniku weryfikacji](weryfikacja/03-numpy-pandas-wektory-i-ewaluacje.md)).

## Ćwiczenia

1. **Wstępna normalizacja wektorów (*unit vectors*):** Jeśli wszystkie dokumenty w indeksie znormalizujesz **raz** przy ingestii (`D_norm = dokumenty / normy[:, None]`), to w czasie wyszukiwania podobieństwo kosinusowe redukuje się do samego iloczynu skalarnego `D_norm @ q_norm`. Zaimplementuj funkcję `normalizuj_macierz(m)` i sprawdź w benchmarku, o ile jeszcze szybciej działa wyszukiwanie bez liczenia `np.linalg.norm(dokumenty, axis=1)` przy każdym zapytaniu.
2. **Szybsze Top-K przez `np.argpartition`:** W `top_k_indeksy` użyliśmy pełnego sortowania `np.argsort(wyniki)` o złożoności $O(N \log N)$. Dla $N = 100\thinspace 000$ i $k = 5$ szybsze jest częściowe partycjonowanie `np.argpartition(wyniki, -k_eff)[-k_eff:]` w czasie $O(N)$, a następnie posortowanie wyłącznie tych $k$ kandydatów. Przepisz `top_k_indeksy` na `argpartition` i potwierdź, że testy nadal przechodzą.
3. **Koszt na 1 000 udanych odpowiedzi w `pandas`:** Rozszerz `podsumuj_ewaluacje_i_zapisz_parquet` o kolumnę `koszt_na_1k_udanych_usd = (laczny_koszt_usd / liczba_udanych) * 1000`. Wyjaśnij na liczbach z naszego testu (`claude-sonnet`: 100% pass rate, \$0,0135/zapytanie vs `gpt-mini`: 50% pass rate, \$0,002/zapytanie), który model ma niższy efektywny koszt uzyskania poprawnej odpowiedzi.

<details>
<summary>Rozwiązania referencyjne</summary>

1. **Wstępna normalizacja przy ingestii:**
   ```python
   def normalizuj_macierz(m: MacierzFloat32) -> MacierzFloat32:
       normy = np.linalg.norm(m, axis=1, keepdims=True)
       bezpieczne = np.where(normy == 0.0, 1.0, normy)
       return (m / bezpieczne).astype(np.float32)
   ```
   W czasie zapytania odpada cały przebieg liczenia norm dla $N$ dokumentów (oszczędzasz ~30–50% czasu zapytania i połowę przepustowości pamięci RAM — dokładnie tę optymalizację stosują indeksy wektorowe w trybie *dot product* na znormalizowanych wektorach OpenAI).

2. **Top-K w czasie $O(N)$ z `argpartition`:**
   ```python
   kandydaci = np.argpartition(wyniki, -k_eff)[-k_eff:]
   posortowane = kandydaci[np.argsort(wyniki[kandydaci])[::-1]]
   ```
   `argpartition` gwarantuje, że `k_eff` największych elementów znajdzie się na końcu tablicy, ale w dowolnej kolejności — dlatego sortujemy wyłącznie mały wycinek długości `k_eff` w czasie $O(k \log k)$.

3. **Efektywny koszt 1 000 poprawnych odpowiedzi:**
   - `claude-sonnet`: 2 udane z 2, koszt łączny \$0,027 → \$13,50 za 1 000 poprawnych odpowiedzi.
   - `gpt-mini`: 1 udana z 2, koszt łączny \$0,004 → \$4,00 za 1 000 poprawnych odpowiedzi — ale połowa użytkowników dostaje złą odpowiedź! Dlatego w FinOps nigdy nie porównujesz samego kosztu zapytania w oderwaniu od progu jakości (`pass_rate` / *Eval Gate* w Module 10).

</details>

## Ściągawka

| Operacja AI | Narzędzie | Złożoność / koszt pamięci | Typowa pułapka |
| :--- | :--- | :--- | :--- |
| Przechowywanie 1M wektorów 1536-D | `np.float32` (`ndarray`) | $10^6 \times 1536 \times 4\text{ B} \approx 6{,}14\text{ GB}$ | `float64` podwaja RAM bez zysku w jakości RAG |
| Podobieństwo kosinusowe $N$ dokumentów | `(D @ q) / (norm_D * norm_q)` | 1,73 ms dla 5k × 768 (85,6× szybciej niż pętla) | Wektor zerowy daje `NaN`, który psuje sortowanie Top-K |
| Wybór Top-K kandydatów | `np.argpartition` + sort małego wycinka | $O(N + k \log k)$ zamiast $O(N \log N)$ | `argpartition` nie sortuje wybranych $k$ elementów |
| Logowanie wyników ewaluacji w locie | JSONL (dopisywanie linia po linii) | Odporny na przerwanie procesu | Duży rozmiar na dysku, brak typów kolumnowych |
| Archiwizacja i analiza metryk | `pandas` + `pyarrow` (Parquet) | 4–10× mniejszy rozmiar, pełne typy | Zawsze waliduj obecność wymaganych kolumn po odczycie |

## Podsumowanie

1. Ciągły układ pamięci `numpy.ndarray` (`float32`) oraz delegowanie mnożenia macierzy `@` do natywnego BLAS (ze zwolnieniem GIL) przyspieszyło wyszukiwanie kosinusowe na 5 000 wektorach 768-D **85,6-krotnie** względem pętli w Pythonie (1,73 ms vs 147,82 ms).
2. Ochrona przed wektorami zerowymi (`np.where`) w połączeniu z `filterwarnings = ["error::RuntimeWarning"]` w `pytest` chroni pipeline RAG przed cichym zatruciem rankingu wartościami `NaN`.
3. `pandas` + `pyarrow` (Parquet) zamyka Część I kursu (Produkcyjny Python dla AI): masz już pełny, zweryfikowany na żywo warsztat `uv`, `ruff`, `mypy --strict`, `Pydantic v2`, `asyncio`, `httpx`, `FastAPI` SSE oraz `numpy`/`pandas` i jesteś gotowy na Część II — najpierw fundamenty działania LLM pod spodem (Moduł 3), a potem pracę z trzema dostawcami Frontier API (Moduł 4).

---

**Poprzednia lekcja:** [2. Produkcyjny serwer `FastAPI`: `lifespan`, SSE i detekcja rozłączenia klienta](02-fastapi-sse-i-rozlaczenia.md) · **Następny moduł:** [Moduł 3: Fundamenty LLM dla AI Engineera — jak działają modele pod spodem](../03-fundamenty-llm-dla-ai-engineera/README.md) · [Spis treści modułu](README.md) · [Spis treści serii](../README.md)
