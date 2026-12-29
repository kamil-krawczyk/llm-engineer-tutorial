# plik: 03-sampling-i-kwantyzacja/test_sampling_i_kwantyzacja.py
from __future__ import annotations

import numpy as np
import pytest

from sampling_i_kwantyzacja import (
    Kandydat,
    filtr_min_p,
    filtr_top_k,
    filtr_top_p,
    kwantyzuj_blok_symetrycznie,
    maskuj_logity_dozwolone,
    porownaj_kwantyzacje_vram,
    softmax_z_temperatura,
    zademonstruj_nielacznosc_fp16,
    zastosuj_repeat_penalty,
)


def _bazowi_kandydaci() -> list[Kandydat]:
    return [
        Kandydat("NIP", 4.2),
        Kandydat("konta", 3.5),
        Kandydat("zamówienia", 2.1),
        Kandydat("telefonu", 0.8),
        Kandydat("smoka", -1.5),
    ]


def test_softmax_i_filtry_samplingu() -> None:
    greedy = softmax_z_temperatura(_bazowi_kandydaci(), 0.0)
    assert greedy[0].prob == 1.0
    assert greedy[1].prob == 0.0

    r1 = softmax_z_temperatura(_bazowi_kandydaci(), 1.0)
    assert sum(k.prob for k in r1) == pytest.approx(1.0)
    assert len(filtr_top_k(r1, 3)) == 3
    assert len(filtr_top_p(r1, 0.90)) == 2
    assert [k.token for k in filtr_min_p(r1, 0.05)] == ["NIP", "konta", "zamówienia"]


def test_repeat_penalty_dla_dodatniego_i_ujemnego_logitu() -> None:
    po = zastosuj_repeat_penalty(_bazowi_kandydaci(), {"NIP", "smoka"}, 1.5)
    assert po[0].logit == pytest.approx(4.2 / 1.5)
    assert po[4].logit == pytest.approx(-1.5 * 1.5)


def test_maskowanie_logitow_wymusza_schemat() -> None:
    kandydaci = [
        Kandydat('"może"', 5.0),
        Kandydat('"ok"', 3.2),
        Kandydat('"error"', 2.5),
    ]
    zamaskowane = maskuj_logity_dozwolone(kandydaci, {'"ok"', '"error"'})
    po_softmax = softmax_z_temperatura(zamaskowane, 1.0)
    mapa = {k.token: k.prob for k in po_softmax}
    assert mapa['"może"'] == 0.0
    assert mapa['"ok"'] + mapa['"error"'] == pytest.approx(1.0)
    assert mapa['"ok"'] > mapa['"error"']


def test_nielacznosc_fp16_zmienia_wynik() -> None:
    lewo, prawo = zademonstruj_nielacznosc_fp16()
    assert lewo != prawo


def test_outlier_psuje_kwantyzacje_int4_i_vram_70b() -> None:
    czysty = np.array([0.12, -0.25, 0.31, -0.18, 0.09, -0.22, 0.15, -0.28], dtype=np.float64)
    z_outlierem = np.array([0.12, -0.25, 0.31, -0.18, 0.09, -0.22, 0.15, 12.0], dtype=np.float64)

    wynik_czysty = kwantyzuj_blok_symetrycznie(czysty, bity=4)
    wynik_outlier = kwantyzuj_blok_symetrycznie(z_outlierem, bity=4)
    assert wynik_outlier.blad_sredni_mae > wynik_czysty.blad_sredni_mae * 5.0

    profile = porownaj_kwantyzacje_vram(70.0)
    assert profile[0].min_gpu_80gb == 3  # FP16 ~130 GiB -> min 3x 80 GB
    assert profile[2].min_gpu_80gb == 1  # INT4 ~36 GiB -> mieści się na 1x 80 GB
