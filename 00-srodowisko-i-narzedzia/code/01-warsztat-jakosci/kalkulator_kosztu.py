# plik: 01-warsztat-jakosci/kalkulator_kosztu.py
"""Prosty kalkulator kosztu tokenów demonstrujący ścisłe typowanie w Pythonie."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class CennikModelu:
    """Stawki w dolarach amerykańskich za 1 milion tokenów."""

    nazwa: str
    wejscie_za_1m_usd: float
    wyjscie_za_1m_usd: float
    cache_wejscie_za_1m_usd: float


def policz_koszt_zapytania(
    cennik: CennikModelu,
    tokeny_wejsciowe: int,
    tokeny_wyjsciowe: int,
    tokeny_z_cache: int = 0,
) -> float:
    """Zwraca koszt pojedynczego wywołania LLM w USD.

    `tokeny_z_cache` stanowią podzbiór `tokeny_wejsciowe` obsłużony z Prompt Cache.
    """
    if tokeny_wejsciowe < 0 or tokeny_wyjsciowe < 0 or tokeny_z_cache < 0:
        raise ValueError("Liczba tokenów nie może być ujemna.")
    if tokeny_z_cache > tokeny_wejsciowe:
        raise ValueError(
            "Liczba tokenów z cache nie może przekraczać łącznej liczby tokenów wejściowych."
        )

    tokeny_pelne = tokeny_wejsciowe - tokeny_z_cache
    koszt_wejscia = (tokeny_pelne / 1_000_000) * cennik.wejscie_za_1m_usd
    koszt_cache = (tokeny_z_cache / 1_000_000) * cennik.cache_wejscie_za_1m_usd
    koszt_wyjscia = (tokeny_wyjsciowe / 1_000_000) * cennik.wyjscie_za_1m_usd
    return round(koszt_wejscia + koszt_cache + koszt_wyjscia, 8)


def main() -> None:
    przykladowy_cennik = CennikModelu(
        nazwa="frontier-standard",
        wejscie_za_1m_usd=3.00,
        wyjscie_za_1m_usd=15.00,
        cache_wejscie_za_1m_usd=0.30,
    )
    bez_cache = policz_koszt_zapytania(przykladowy_cennik, 8_000, 400, tokeny_z_cache=0)
    z_cache = policz_koszt_zapytania(przykladowy_cennik, 8_000, 400, tokeny_z_cache=7_200)
    oszczednosc_pct = ((bez_cache - z_cache) / bez_cache) * 100
    print(f"Model: {przykladowy_cennik.nazwa}")
    print(f"Koszt bez cache: ${bez_cache:.6f}")
    print(f"Koszt z cache:   ${z_cache:.6f}")
    print(f"Oszczędność:     {oszczednosc_pct:.1f}%")


if __name__ == "__main__":
    main()
