# plik: 01-kalkulatory-system-design/capacity_planner.py
"""Kalkulatory na rozmowy LLM System Design: QPS, FinOps, GPU HA (N+1) i Voice SLO."""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class RaportCase100k:
    srednie_qps: float
    szczytowe_qps: float
    koszt_bez_optymalizacji_mies_usd: float
    koszt_z_routingiem_mies_usd: float
    oszczednosc_procent: float


def policz_system_100k_zgloszen(
    *,
    zgloszen_dziennie: int = 100_000,
    mnoznik_szczytu: float = 3.0,
    cache_hit_rate: float = 0.30,
    udzial_taniego_modelu: float = 0.80,
    koszt_1_frontier_usd: float = 0.008,
    koszt_1_tani_usd: float = 0.0005,
    udzial_batch_api: float = 0.40,
) -> RaportCase100k:
    """Liczy QPS i miesięczny rachunek dla 100k zgłoszeń/dzień (Cache + Routing + Batch API)."""
    sr_qps = zgloszen_dziennie / 86_400.0
    peak_qps = sr_qps * mnoznik_szczytu

    mies_bez_opt = zgloszen_dziennie * 30 * koszt_1_frontier_usd

    # Ruch przepuszczony po Semantic Cache
    do_llm = zgloszen_dziennie * 30 * (1.0 - cache_hit_rate)
    sr_koszt_po_routingu = (
        udzial_taniego_modelu * koszt_1_tani_usd
        + (1.0 - udzial_taniego_modelu) * koszt_1_frontier_usd
    )
    # Batch API daje 50% rabatu na część asynchroniczną (udzial_batch_api)
    mnoznik_batch = (1.0 - udzial_batch_api) * 1.0 + udzial_batch_api * 0.5
    mies_z_opt = do_llm * sr_koszt_po_routingu * mnoznik_batch

    oszczednosc_pct = ((mies_bez_opt - mies_z_opt) / mies_bez_opt) * 100.0
    return RaportCase100k(
        srednie_qps=round(sr_qps, 2),
        szczytowe_qps=round(peak_qps, 2),
        koszt_bez_optymalizacji_mies_usd=round(mies_bez_opt, 2),
        koszt_z_routingiem_mies_usd=round(mies_z_opt, 2),
        oszczednosc_procent=round(oszczednosc_pct, 1),
    )


def policz_liczbe_gpu_ha(
    *,
    szczytowe_qps: float,
    sr_tokenow_out: int,
    wydajnosc_1_gpu_tok_s: float,
    zapas_utylizacji: float = 0.70,
) -> int:
    """Wylicza liczbę kart GPU z zapasem obciążenia (70%) i redundancją N+1 (High Availability)."""
    if wydajnosc_1_gpu_tok_s <= 0 or not (0.1 <= zapas_utylizacji <= 1.0):
        raise ValueError("Niepoprawne parametry wydajności lub utylizacji GPU.")
    wymagane_tok_s = szczytowe_qps * sr_tokenow_out
    efektywne_tok_s_na_gpu = wydajnosc_1_gpu_tok_s * zapas_utylizacji
    podstawowe = math.ceil(wymagane_tok_s / efektywne_tok_s_na_gpu)
    return max(1, podstawowe) + 1  # +1 karta dla redundancji N+1


def sprawdz_budzet_latencji_voice(
    *,
    vad_ms: float,
    stt_ms: float,
    llm_pierwsze_zdanie_ms: float,
    tts_pierwsza_klatka_ms: float,
    siec_rtt_ms: float = 40.0,
    slo_ms: float = 800.0,
) -> tuple[bool, float]:
    """Sprawdza, czy kaskada głosowa mieści się w budżecie czasu rzeczywistego (< 800 ms)."""
    lacznie = round(
        vad_ms + stt_ms + llm_pierwsze_zdanie_ms + tts_pierwsza_klatka_ms + siec_rtt_ms,
        1,
    )
    return lacznie <= slo_ms, lacznie
