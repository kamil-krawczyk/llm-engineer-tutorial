# plik: 01-warsztat-jakosci/test_kalkulator_kosztu.py
"""Testy jednostkowe kalkulatora kosztu tokenów."""

from __future__ import annotations

import pytest

from kalkulator_kosztu import CennikModelu, policz_koszt_zapytania

CENNIK = CennikModelu(
    nazwa="frontier-standard",
    wejscie_za_1m_usd=3.00,
    wyjscie_za_1m_usd=15.00,
    cache_wejscie_za_1m_usd=0.30,
)


def test_koszt_bez_cache() -> None:
    # 8000 * 3 / 1e6 = 0.024; 400 * 15 / 1e6 = 0.006 -> razem 0.030 USD
    assert policz_koszt_zapytania(CENNIK, 8_000, 400) == pytest.approx(0.03)


def test_koszt_z_prompt_cache() -> None:
    # 800 * 3 / 1e6 = 0.0024; 7200 * 0.30 / 1e6 = 0.00216; 400 * 15 / 1e6 = 0.006 -> 0.01056
    assert policz_koszt_zapytania(CENNIK, 8_000, 400, tokeny_z_cache=7_200) == pytest.approx(
        0.01056
    )


def test_odrzuca_ujemne_tokeny() -> None:
    with pytest.raises(ValueError, match="nie może być ujemna"):
        policz_koszt_zapytania(CENNIK, -1, 100)


def test_odrzuca_cache_wiekszy_niz_wejscie() -> None:
    with pytest.raises(ValueError, match="nie może przekraczać"):
        policz_koszt_zapytania(CENNIK, 1_000, 100, tokeny_z_cache=1_500)
