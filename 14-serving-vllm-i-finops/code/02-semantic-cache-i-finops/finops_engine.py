# plik: 02-semantic-cache-i-finops/finops_engine.py
"""Semantic Cache (kosinus + TTL), Multi-Tenant Token Limiter i kalkulator TCO Build vs Buy."""

from __future__ import annotations

import time
from dataclasses import dataclass, field

import numpy as np
from numpy.typing import NDArray


@dataclass(frozen=True, slots=True)
class WpisCache:
    wektor: NDArray[np.float32]
    odpowiedz: str
    wygasa_o: float


@dataclass(slots=True)
class SemanticCache:
    """Semantyczny cache (wzorzec Redis Vector Search) zwracający odpowiedź za $0 przy trafieniu."""

    prog_podobienstwa: float = 0.92
    ttl_sekundy: float = 3600.0
    _wpisy: list[WpisCache] = field(default_factory=list)

    def zapisz(self, wektor: list[float], odpowiedz: str, *, teraz: float | None = None) -> None:
        arr = np.asarray(wektor, dtype=np.float32)
        norma = float(np.linalg.norm(arr))
        if norma == 0.0:
            raise ValueError("Wektor embeddingu nie może być zerowy.")
        znormalizowany = arr / norma
        czas = time.monotonic() if teraz is None else teraz
        self._wpisy.append(
            WpisCache(wektor=znormalizowany, odpowiedz=odpowiedz, wygasa_o=czas + self.ttl_sekundy)
        )

    def szukaj(self, wektor_zapytania: list[float], *, teraz: float | None = None) -> str | None:
        """Zwraca odpowiedź z cache, jeśli kosinus >= prog_podobienstwa i wpis nie wygasł."""
        czas = time.monotonic() if teraz is None else teraz
        aktywne = [w for w in self._wpisy if w.wygasa_o > czas]
        if not aktywne:
            return None

        q = np.asarray(wektor_zapytania, dtype=np.float32)
        norma_q = float(np.linalg.norm(q))
        if norma_q == 0.0:
            return None
        q_norm = q / norma_q

        macierz = np.stack([w.wektor for w in aktywne])
        podobienstwa = macierz @ q_norm
        najlepszy_idx = int(np.argmax(podobienstwa))
        if float(podobienstwa[najlepszy_idx]) >= self.prog_podobienstwa:
            return aktywne[najlepszy_idx].odpowiedz
        return None


@dataclass(slots=True)
class MultiTenantTokenLimiter:
    """Budżet tokenów per najemca (tenant) w oknie rozliczeniowym — ochrona przed noisy neighbor."""

    limit_tokenow_na_tenanta: int
    _zuzycie: dict[str, int] = field(default_factory=dict)

    def zarezerwuj(self, tenant_id: str, tokeny: int) -> bool:
        aktualne = self._zuzycie.get(tenant_id, 0)
        if aktualne + tokeny > self.limit_tokenow_na_tenanta:
            return False
        self._zuzycie[tenant_id] = aktualne + tokeny
        return True

    def pozostalo(self, tenant_id: str) -> int:
        return max(0, self.limit_tokenow_na_tenanta - self._zuzycie.get(tenant_id, 0))


@dataclass(frozen=True, slots=True)
class PorownanieTCO:
    koszt_api_mies_usd: float
    koszt_gpu_mies_usd: float
    rekomendacja: str


def porownaj_build_vs_buy_tco(
    *,
    zapytan_dziennie: int,
    sr_tokenow_in: int,
    sr_tokenow_out: int,
    cena_api_in_1m: float,
    cena_api_out_1m: float,
    koszt_1_gpu_godzina_usd: float,
    liczba_gpu_ha: int = 2,
) -> PorownanieTCO:
    """Porównuje miesięczny koszt API per-token z własnym klastrem GPU 24/7 (z redundancją HA)."""
    koszt_1_req = (
        (sr_tokenow_in / 1_000_000) * cena_api_in_1m
        + (sr_tokenow_out / 1_000_000) * cena_api_out_1m
    )
    koszt_api_mies = round(zapytan_dziennie * 30 * koszt_1_req, 2)
    koszt_gpu_mies = round(liczba_gpu_ha * koszt_1_gpu_godzina_usd * 24 * 30, 2)
    rekomendacja = "BUILD (własne vLLM/GPU)" if koszt_gpu_mies < koszt_api_mies else "BUY (API)"
    return PorownanieTCO(
        koszt_api_mies_usd=koszt_api_mies,
        koszt_gpu_mies_usd=koszt_gpu_mies,
        rekomendacja=rekomendacja,
    )
