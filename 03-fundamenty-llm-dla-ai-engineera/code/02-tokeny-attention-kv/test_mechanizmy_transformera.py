# plik: 02-tokeny-attention-kv/test_mechanizmy_transformera.py
from __future__ import annotations

import numpy as np
import pytest

from mechanizmy_transformera import (
    ArchitekturaLLM,
    MiniBPE,
    oblicz_kv_cache_bajty,
    oszacuj_prefill_i_decode,
    self_attention_numpy,
)


def test_mini_bpe_roundtrip_i_narzut_polskiego() -> None:
    korpus_en = (
        "The invoice payment system processes financial records and validates "
        "customer billing requests automatically. " * 20
        + "Faktura. "
    )
    bpe = MiniBPE()
    bpe.trenuj(korpus_en, liczba_polaczen=70)

    tekst_en = "The invoice payment system validates customer billing records."
    tekst_pl = "System płatności faktur weryfikuje dokumenty księgowe klientów."
    tok_en = bpe.koduj(tekst_en)
    tok_pl = bpe.koduj(tekst_pl)

    # Roundtrip bez utraty nawet polskich znaków diakrytycznych i emoji.
    assert bpe.dekoduj(tok_pl) == tekst_pl
    assert bpe.dekoduj(bpe.koduj("Zażółć gęślą jaźń — €")) == "Zażółć gęślą jaźń — €"
    # Na korpusie anglojęzycznym polski wymaga zauważalnie więcej tokenów.
    assert len(tok_pl) > len(tok_en) * 1.4


def test_self_attention_maska_przyczynowa_i_kontekst() -> None:
    # 3 tokeny: ["stare", "drzwi", "zamek"] (d_k = 2).
    q = np.array([[0.0, 1.0], [1.0, 0.0], [2.0, 0.0]], dtype=np.float64)
    k = np.array([[0.0, 1.0], [2.0, 0.0], [0.0, 0.0]], dtype=np.float64)
    v = np.array([[10.0, 0.0], [0.0, 10.0], [0.0, 0.0]], dtype=np.float64)

    wyjscie, wagi = self_attention_numpy(q, k, v, maska_przyczynowa=True)

    # Maska przyczynowa: token 0 nie może patrzeć na tokeny 1 i 2 (waga = 0).
    assert wagi[0, 1] == 0.0
    assert wagi[0, 2] == 0.0
    assert wagi[1, 2] == 0.0
    # Wiersze wag sumują się do 1.0.
    assert np.allclose(np.sum(wagi, axis=-1), 1.0)
    # Token "zamek" (wiersz 2) skupia najwięcej uwagi na "drzwi" (kolumna 1).
    assert wagi[2, 1] > 0.80
    assert wyjscie[2, 1] > wyjscie[2, 0]


def test_kv_cache_wzor_i_gqa() -> None:
    arch = ArchitekturaLLM("Klasa-8B", warstwy=32, glowice_q=32, glowice_kv=8, wymiar_glowicy=128)
    assert arch.wspolczynnik_gqa == 4.0
    # 2 * 32 * 8 * 128 * 2 B = 131 072 B (128 KiB) na token -> dla 4096 tokenów dokładnie 512 MiB.
    bajty = oblicz_kv_cache_bajty(arch, kontekst=4096, bajty_na_element=2, sloty=1)
    assert bajty == 512 * 1024 * 1024
    # 4 równoległe sloty = dokładnie 4x więcej pamięci.
    assert oblicz_kv_cache_bajty(arch, kontekst=4096, bajty_na_element=2, sloty=4) == 4 * bajty


def test_prefill_vs_decode_skalowanie() -> None:
    krotki = oszacuj_prefill_i_decode(8.0, 2.0, 1024, 128 * 1024**2, 150.0, 900.0)
    dlugi = oszacuj_prefill_i_decode(8.0, 2.0, 8192, 1024 * 1024**2, 150.0, 900.0)
    # 8x dłuższy prompt -> 8x dłuższy prefill (TTFT).
    assert dlugi.ttft_ms == pytest.approx(krotki.ttft_ms * 8.0, rel=1e-6)
    # Większy KV Cache spowalnia również fazę decode.
    assert dlugi.itl_ms > krotki.itl_ms
    assert dlugi.decode_tok_na_s < krotki.decode_tok_na_s
