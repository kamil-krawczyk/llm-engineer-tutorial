# plik: 02-caching-i-batch/test_caching_i_batch.py
"""Testy detektora stabilności Prompt Cache, kalkulatora ekonomii i Batch API JSONL."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from caching_i_batch import (
    ZadanieBatch,
    parsuj_wyniki_batch_jsonl,
    policz_ekonomie_prompt_cache,
    sprawdz_prefiks_pod_prompt_cache,
    zapisz_plik_batch_openai_jsonl,
)


def test_wykrywa_timestamp_i_user_id_uniewazniajace_cache() -> None:
    zepsuty_prefiks = (
        "Current time: 2026-12-29 13:42:11\n"
        "user_id: usr_42\n"
        + ("Stały regulamin firmy. " * 250)
    )
    raport = sprawdz_prefiks_pod_prompt_cache(zepsuty_prefiks)
    assert raport.stabilny is False
    assert "znacznik_czasu_iso" in raport.wykryte_zagrozenia
    assert "id_sesji_lub_uzytkownika" in raport.wykryte_zagrozenia
    assert raport.spelnia_prog_1024 is True


def test_czysty_prefiks_przechodzi_walidacje_cache() -> None:
    czysty_prefiks = "Zasady klasyfikacji zgłoszeń B2B. " * 150
    raport = sprawdz_prefiks_pod_prompt_cache(czysty_prefiks)
    assert raport.stabilny is True
    assert raport.wykryte_zagrozenia == []
    assert raport.spelnia_prog_1024 is True


def test_ekonomia_prompt_cache_uwzglednia_doplate_za_zapis_cache() -> None:
    # 0% trafień (100% miss -> płacimy stawkę zapisu 3.75 zamiast 3.00 -> drożej niż bez cache!)
    sam_zapis = policz_ekonomie_prompt_cache(
        zapytania_dziennie=100,
        tokeny_prefiksu=8_000,
        tokeny_dynamiczne_wejscia=200,
        tokeny_wyjscia=200,
        wspolczynnik_trafien_cache=0.0,
    )
    assert sam_zapis.koszt_z_cache_usd > sam_zapis.koszt_bez_cache_usd

    # 90% trafień przy 10k zapytań/dzień -> oszczędność przekracza $5000/miesiąc
    wysokie_trafienia = policz_ekonomie_prompt_cache(
        zapytania_dziennie=10_000,
        tokeny_prefiksu=8_000,
        tokeny_dynamiczne_wejscia=500,
        tokeny_wyjscia=400,
        wspolczynnik_trafien_cache=0.90,
    )
    assert wysokie_trafienia.oszczednosc_usd > 5_000.0
    assert wysokie_trafienia.oszczednosc_procent > 55.0


def test_batch_api_zapis_odrzuca_duplikaty_i_parsuje_czesciowe_bledy(tmp_path: Path) -> None:
    wejscie = tmp_path / "batch_in.jsonl"
    with pytest.raises(ValueError, match="unikalne"):
        zapisz_plik_batch_openai_jsonl(
            [
                ZadanieBatch(custom_id="req-1", system_prompt="sys", user_prompt="a"),
                ZadanieBatch(custom_id="req-1", system_prompt="sys", user_prompt="b"),
            ],
            wejscie,
        )

    liczba = zapisz_plik_batch_openai_jsonl(
        [
            ZadanieBatch(custom_id="req-1", system_prompt="sys", user_prompt="Faktura 1"),
            ZadanieBatch(custom_id="req-2", system_prompt="sys", user_prompt="Faktura 2"),
        ],
        wejscie,
    )
    assert liczba == 2
    pierwszy = json.loads(wejscie.read_text(encoding="utf-8").splitlines()[0])
    assert pierwszy["url"] == "/v1/chat/completions"

    wyjscie = tmp_path / "batch_out.jsonl"
    wyjscie.write_text(
        json.dumps(
            {
                "custom_id": "req-1",
                "error": None,
                "response": {
                    "status_code": 200,
                    "body": {"choices": [{"message": {"content": "OK-1"}}]},
                },
            }
        )
        + "\n"
        + json.dumps({"custom_id": "req-2", "error": {"code": "rate_limit"}, "response": None})
        + "\n",
        encoding="utf-8",
    )

    sukcesy, bledy = parsuj_wyniki_batch_jsonl(wyjscie)
    assert sukcesy == {"req-1": "OK-1"}
    assert "req-2" in bledy
