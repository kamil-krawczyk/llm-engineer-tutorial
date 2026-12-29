# plik: 02-semantic-cache-i-finops/test_finops_engine.py
"""Testy Semantic Cache, Multi-Tenant Token Limitera oraz kalkulatora FinOps TCO."""

from __future__ import annotations

from finops_engine import MultiTenantTokenLimiter, SemanticCache, porownaj_build_vs_buy_tco


def test_semantic_cache_trafia_parafraze_odrzuca_inne_pytanie_i_respektuje_ttl() -> None:
    cache = SemanticCache(prog_podobienstwa=0.92, ttl_sekundy=60.0)
    cache.zapisz([1.0, 0.0, 0.0], "Zwrot trwa 14 dni.", teraz=100.0)

    # Bliska parafraza (kosinus ~0.995 >= 0.92) -> HIT za $0
    assert cache.szukaj([0.99, 0.1, 0.0], teraz=120.0) == "Zwrot trwa 14 dni."

    # Inne pytanie (kosinus 0.0 < 0.92) -> MISS (brak fałszywego trafienia!)
    assert cache.szukaj([0.0, 1.0, 0.0], teraz=120.0) is None

    # Po wygaśnięciu TTL (161.0 > 160.0) -> MISS
    assert cache.szukaj([1.0, 0.0, 0.0], teraz=161.0) is None


def test_multi_tenant_limiter_izoluje_budzety_najemcow() -> None:
    limiter = MultiTenantTokenLimiter(limit_tokenow_na_tenanta=1_000)
    assert limiter.zarezerwuj("firma_a", 700) is True
    assert limiter.zarezerwuj("firma_a", 400) is False  # przekracza 1000
    assert limiter.pozostalo("firma_a") == 300
    # Inny najemca ma własny, nienaruszony budżet!
    assert limiter.zarezerwuj("firma_b", 900) is True


def test_finops_build_vs_buy_rekomenduje_api_dla_malego_ruchu_i_gpu_dla_duzego() -> None:
    maly_ruch = porownaj_build_vs_buy_tco(
        zapytan_dziennie=5_000,
        sr_tokenow_in=1_000,
        sr_tokenow_out=200,
        cena_api_in_1m=1.0,
        cena_api_out_1m=4.0,
        koszt_1_gpu_godzina_usd=1.20,
        liczba_gpu_ha=2,
    )
    assert maly_ruch.rekomendacja == "BUY (API)"
    assert maly_ruch.koszt_api_mies_usd < maly_ruch.koszt_gpu_mies_usd

    duzy_ruch = porownaj_build_vs_buy_tco(
        zapytan_dziennie=150_000,
        sr_tokenow_in=1_000,
        sr_tokenow_out=200,
        cena_api_in_1m=1.0,
        cena_api_out_1m=4.0,
        koszt_1_gpu_godzina_usd=1.20,
        liczba_gpu_ha=2,
    )
    assert duzy_ruch.rekomendacja == "BUILD (własne vLLM/GPU)"
    assert duzy_ruch.koszt_gpu_mies_usd < duzy_ruch.koszt_api_mies_usd
