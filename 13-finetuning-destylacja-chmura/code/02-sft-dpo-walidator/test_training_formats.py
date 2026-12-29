# plik: 02-sft-dpo-walidator/test_training_formats.py
"""Testy walidatora formatów SFT JSONL (OpenAI API) i par preferencji DPO."""

from __future__ import annotations

import json

from training_formats import zwaliduj_jsonl_dpo, zwaliduj_jsonl_sft


def test_walidator_sft_akceptuje_poprawny_rekord_i_odrzuca_brak_asystenta() -> None:
    dobry = json.dumps(
        {
            "messages": [
                {"role": "system", "content": "Klasyfikuj zgłoszenia."},
                {"role": "user", "content": "Nie działa płatność kartą."},
                {"role": "assistant", "content": '{"kategoria": "platnosci"}'},
            ]
        }
    )
    zly_koniec = json.dumps(
        {
            "messages": [
                {"role": "system", "content": "Klasyfikuj zgłoszenia."},
                {"role": "user", "content": "Brak odpowiedzi asystenta."},
            ]
        }
    )

    poprawne, bledy = zwaliduj_jsonl_sft([dobry, zly_koniec])
    assert len(poprawne) == 1
    assert len(bledy) == 1
    assert "assistant" in bledy[0]


def test_walidator_dpo_blokuje_identyczne_chosen_i_rejected() -> None:
    dobra_para = json.dumps(
        {
            "prompt": "Podaj termin zwrotu towaru.",
            "chosen": "Masz 14 dni kalendarzowych na zwrot zgodnie z regulaminem [1].",
            "rejected": "Chyba 30 dni, ale nie jestem pewien.",
        }
    )
    zla_para = json.dumps(
        {
            "prompt": "Podaj termin zwrotu towaru.",
            "chosen": "Masz 14 dni.",
            "rejected": "  Masz 14 dni. ",
        }
    )

    poprawne, bledy = zwaliduj_jsonl_dpo([dobra_para, zla_para])
    assert len(poprawne) == 1
    assert len(bledy) == 1
    assert "muszą się różnić" in bledy[0]
