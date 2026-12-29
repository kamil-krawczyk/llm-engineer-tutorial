# plik: 01-kalkulatory-system-design/test_capacity_planner.py
"""Testy kalkulatorów przepustowości, FinOps, pojemności GPU (N+1) oraz latencji Voice SLO."""

from __future__ import annotations

from capacity_planner import (
    policz_liczbe_gpu_ha,
    policz_system_100k_zgloszen,
    sprawdz_budzet_latencji_voice,
)


def test_case_100k_zgloszen_obcina_koszt_o_ponad_80_procent() -> None:
    raport = policz_system_100k_zgloszen()
    assert raport.srednie_qps == 1.16
    assert raport.szczytowe_qps == 3.47
    assert raport.koszt_bez_optymalizacji_mies_usd == 24_000.0
    assert raport.koszt_z_routingiem_mies_usd < 4_000.0
    assert raport.oszczednosc_procent > 85.0


def test_pojemnosc_gpu_zawsze_uwzglednia_redundancje_n_plus_1() -> None:
    # 5 QPS * 200 tok = 1000 tok/s; 1 GPU przy 70% z 800 tok/s = 560 tok/s -> ceil(1000/560) = 2
    # Z redundancją N+1 -> 3 karty GPU
    assert policz_liczbe_gpu_ha(
        szczytowe_qps=5.0, sr_tokenow_out=200, wydajnosc_1_gpu_tok_s=800.0
    ) == 3


def test_budzet_latencji_voice_weryfikuje_slo_800ms() -> None:
    ok, ms = sprawdz_budzet_latencji_voice(
        vad_ms=180.0,
        stt_ms=120.0,
        llm_pierwsze_zdanie_ms=280.0,
        tts_pierwsza_klatka_ms=120.0,
        siec_rtt_ms=40.0,
    )
    assert ok is True
    assert ms == 740.0

    ok_wolny, ms_wolny = sprawdz_budzet_latencji_voice(
        vad_ms=300.0,
        stt_ms=200.0,
        llm_pierwsze_zdanie_ms=500.0,
        tts_pierwsza_klatka_ms=200.0,
    )
    assert ok_wolny is False
    assert ms_wolny > 800.0
