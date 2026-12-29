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
