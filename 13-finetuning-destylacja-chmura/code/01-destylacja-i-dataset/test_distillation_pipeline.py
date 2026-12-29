# plik: 01-destylacja-i-dataset/test_distillation_pipeline.py
"""Testy kalkulatora destylacji, deduplikacji syntetycznej i detektora data leakage."""

from __future__ import annotations

import pytest

from distillation_pipeline import (
    PrzykladSyntetyczny,
    filtruj_i_deduplikuj,
    policz_oplacalnosc_destylacji,
    wykryj_data_leakage,
)


def test_ekonomia_destylacji_pokazuje_ponad_10x_redukcje_i_szybki_zwrot() -> None:
    raport = policz_oplacalnosc_destylacji(
        zapytan_dziennie=50_000,
        sr_tokenow_in=1_200,
        sr_tokenow_out=250,
        cena_in_nauczyciel_1m=5.0,
        cena_out_nauczyciel_1m=25.0,
        cena_in_uczen_1m=0.30,
        cena_out_uczen_1m=1.20,
        liczba_przykladow_treningowych=1_500,
        koszt_treningu_gpu_usd=40.0,
    )
    assert raport.mnoznik_redukcji_kosztu > 15.0
    assert raport.oszczednosc_miesieczna_usd > 15_000.0
    assert raport.dni_do_zwrotu < 1.0


def test_filtracja_i_deduplikacja_odrzuca_zly_json_i_duplikaty_z_innym_case() -> None:
    surowe = [
        PrzykladSyntetyczny("Klasyfikuj fakturę A", '{"kategoria": "IT", "pilne": false}'),
        PrzykladSyntetyczny("  klasyfikuj   fakturę a ", '{"kategoria": "IT", "pilne": false}'),
        PrzykladSyntetyczny("Klasyfikuj fakturę B", "niepoprawny json {"),
        PrzykladSyntetyczny("Klasyfikuj fakturę C", '{"kategoria": "HR"}'),  # brak klucza 'pilne'
    ]
    czyste = filtruj_i_deduplikuj(
        surowe,
        wymagane_klucze_json=frozenset({"kategoria", "pilne"}),
    )
    assert len(czyste) == 1
    assert czyste[0].prompt == "Klasyfikuj fakturę A"


def test_wykrywanie_data_leakage_lapie_duplikaty_i_bliskie_parafrazy() -> None:
    train = [
        "Jak złożyć wniosek o zwrot kosztów delegacji zagranicznej w systemie ERP?",
        "Jaki jest limit urlopu na żądanie w polskim kodeksie pracy?",
    ]
    test_set = [
        "Jak złożyć wniosek o zwrot kosztów delegacji zagranicznej w systemie ERP",  # prawie 1:1
        "Ile dni trwa okres wypowiedzenia umowy B2B w naszej firmie?",
    ]
    wycieki = wykryj_data_leakage(train, test_set, prog_jaccard=0.70)
    assert len(wycieki) == 1
    idx_train, idx_eval, score = wycieki[0]
    assert (idx_train, idx_eval) == (0, 0)
    assert score == pytest.approx(0.8)
