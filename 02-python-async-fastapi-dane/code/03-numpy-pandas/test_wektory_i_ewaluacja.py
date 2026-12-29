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
