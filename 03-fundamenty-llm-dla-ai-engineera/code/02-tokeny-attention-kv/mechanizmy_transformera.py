# plik: 02-tokeny-attention-kv/mechanizmy_transformera.py
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray


class MiniBPE:
    """Minimalny tokenizer bajtowy BPE (Byte Pair Encoding) napisany od zera.

    Startuje od 256 pojedynczych bajtów UTF-8 (0..255), dzięki czemu nigdy nie
    wyrzuca błędu nieznanego znaku (<UNK>). Podczas treningu łączy najczęstsze
    pary sąsiednich tokenów w nowe symbole o ID >= 256.
    """

    def __init__(self) -> None:
        self.polaczenia: list[tuple[tuple[int, int], int]] = []
        self.slownik: dict[int, bytes] = {i: bytes([i]) for i in range(256)}

    def trenuj(self, korpus: str, liczba_polaczen: int) -> None:
        if liczba_polaczen < 0:
            raise ValueError("liczba_polaczen musi być >= 0")
        sekwencja: list[int] = list(korpus.encode("utf-8"))
        self.polaczenia = []
        self.slownik = {i: bytes([i]) for i in range(256)}

        for krok in range(liczba_polaczen):
            if len(sekwencja) < 2:
                break
            pary = Counter(zip(sekwencja, sekwencja[1:], strict=False))
            najczestsza_para, ile = max(pary.items(), key=lambda x: (x[1], -x[0][0], -x[0][1]))
            if ile < 2:
                break
            nowy_id = 256 + krok
            self.polaczenia.append((najczestsza_para, nowy_id))
            self.slownik[nowy_id] = self.slownik[najczestsza_para[0]] + self.slownik[
                najczestsza_para[1]
            ]
            sekwencja = self._zastap_pare(sekwencja, najczestsza_para, nowy_id)

    @staticmethod
    def _zastap_pare(sekwencja: list[int], para: tuple[int, int], nowy_id: int) -> list[int]:
        wynik: list[int] = []
        i = 0
        n = len(sekwencja)
        while i < n:
            if i + 1 < n and sekwencja[i] == para[0] and sekwencja[i + 1] == para[1]:
                wynik.append(nowy_id)
                i += 2
            else:
                wynik.append(sekwencja[i])
                i += 1
        return wynik

    def koduj(self, tekst: str) -> list[int]:
        sekwencja: list[int] = list(tekst.encode("utf-8"))
        for para, nowy_id in self.polaczenia:
            sekwencja = self._zastap_pare(sekwencja, para, nowy_id)
        return sekwencja

    def dekoduj(self, tokeny: list[int]) -> str:
        surowe = b"".join(self.slownik[t] for t in tokeny)
        return surowe.decode("utf-8", errors="replace")


def self_attention_numpy(
    q: NDArray[np.float64],
    k: NDArray[np.float64],
    v: NDArray[np.float64],
    *,
    maska_przyczynowa: bool = True,
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """Scaled Dot-Product Self-Attention: softmax(Q K^T / sqrt(d_k)) V.

    Gdy maska_przyczynowa=True (jak w decoder-only LLM), każdy token może
    zwracać uwagę wyłącznie na siebie i tokeny wcześniejsze (górny trójkąt = -inf).
    """
    if q.ndim != 2 or k.ndim != 2 or v.ndim != 2:
        raise ValueError("Q, K i V muszą być macierzami 2D (seq_len, d)")
    if q.shape[1] != k.shape[1] or k.shape[0] != v.shape[0]:
        raise ValueError("Niezgodne wymiary macierzy Q, K, V")

    d_k = float(q.shape[1])
    wyniki = (q @ k.T) / np.sqrt(d_k)

    if maska_przyczynowa:
        seq_len = q.shape[0]
        gorny_trojkat = np.triu(np.ones((seq_len, seq_len), dtype=bool), k=1)
        wyniki = np.where(gorny_trojkat, -np.inf, wyniki)

    # Numerycznie stabilny softmax po ostatniej osi (wierszach).
    maks = np.max(wyniki, axis=-1, keepdims=True)
    eksp = np.exp(wyniki - maks)
    wagi: NDArray[np.float64] = eksp / np.sum(eksp, axis=-1, keepdims=True)
    wyjscie: NDArray[np.float64] = wagi @ v
    return wyjscie, wagi


@dataclass(frozen=True, slots=True)
class ArchitekturaLLM:
    """Parametry warstw Transformera decydujące o rozmiarze KV Cache."""

    nazwa: str
    warstwy: int
    glowice_q: int
    glowice_kv: int
    wymiar_glowicy: int

    @property
    def wspolczynnik_gqa(self) -> float:
        return self.glowice_q / self.glowice_kv


def oblicz_kv_cache_bajty(
    arch: ArchitekturaLLM,
    kontekst: int,
    bajty_na_element: int = 2,
    sloty: int = 1,
) -> int:
    """Wzór: 2 (K i V) * warstwy * glowice_kv * wymiar_glowicy * bajty * kontekst * sloty."""
    if kontekst <= 0 or bajty_na_element <= 0 or sloty <= 0:
        raise ValueError("kontekst, bajty_na_element i sloty muszą być > 0")
    na_token = 2 * arch.warstwy * arch.glowice_kv * arch.wymiar_glowicy * bajty_na_element
    return na_token * kontekst * sloty


@dataclass(frozen=True, slots=True)
class SzacunekInferencji:
    """Przybliżone czasy obu faz inferencji dla jednego żądania na GPU."""

    ttft_ms: float
    itl_ms: float
    decode_tok_na_s: float


def oszacuj_prefill_i_decode(
    parametry_aktywne_b: float,
    bajty_na_parametr: float,
    tokeny_promptu: int,
    kv_cache_bajty: int,
    efektywne_tflops_gpu: float,
    efektywna_przepustowosc_gb_s: float,
) -> SzacunekInferencji:
    """Model dachowy (roofline) dla faz Prefill (compute-bound) i Decode (memory-bound).

    - Prefill przetwarza wszystkie tokeny promptu równolegle: koszt ~ 2 * P * N_prompt FLOPs.
    - Decode generuje po 1 tokenie: w każdym kroku GPU musi odczytać całe aktywne wagi + KV Cache.
    """
    if (
        parametry_aktywne_b <= 0
        or bajty_na_parametr <= 0
        or tokeny_promptu <= 0
        or efektywne_tflops_gpu <= 0
        or efektywna_przepustowosc_gb_s <= 0
    ):
        raise ValueError("Wszystkie parametry wydajnościowe muszą być dodatnie")

    # 2 * P_aktywne * N_prompt operacji zmiennoprzecinkowych.
    flops_prefill = 2.0 * (parametry_aktywne_b * 1e9) * tokeny_promptu
    ttft_s = flops_prefill / (efektywne_tflops_gpu * 1e12)

    # W kroku decode (batch=1) odczytujemy z VRAM wagi + aktualny KV Cache.
    bajty_odczytu = parametry_aktywne_b * 1e9 * bajty_na_parametr + kv_cache_bajty
    itl_s = bajty_odczytu / (efektywna_przepustowosc_gb_s * 1e9)
    return SzacunekInferencji(
        ttft_ms=ttft_s * 1000.0,
        itl_ms=itl_s * 1000.0,
        decode_tok_na_s=1.0 / itl_s,
    )


def main() -> None:
    korpus_en = (
        "The invoice payment system processes financial records and validates "
        "customer billing requests automatically. " * 25
        + "Faktura za usługi. "
    )
    bpe_en = MiniBPE()
    bpe_en.trenuj(korpus_en, liczba_polaczen=80)

    zdanie_en = "The invoice payment system validates customer billing records."
    zdanie_pl = "System płatności faktur weryfikuje dokumenty księgowe klientów."
    tok_en = bpe_en.koduj(zdanie_en)
    tok_pl = bpe_en.koduj(zdanie_pl)
    narzut = (len(tok_pl) / len(tok_en) - 1.0) * 100.0
    print("=== 1. MiniBPE (korpus anglojęzyczny, 80 połączeń) ===")
    print(f"  EN: {len(tok_en)} tokenów | PL: {len(tok_pl)} tokenów | narzut PL: {narzut:+.1f}%")

    print("\n=== 2. KV Cache dla architektury 8B (32 warstwy, GQA 4:1, FP16) ===")
    llama_8b = ArchitekturaLLM(
        "Klasa-8B",
        warstwy=32,
        glowice_q=32,
        glowice_kv=8,
        wymiar_glowicy=128,
    )
    for ctx in (4096, 32768, 131072):
        mib = oblicz_kv_cache_bajty(llama_8b, ctx, bajty_na_element=2, sloty=1) / (1024**2)
        print(f"  ctx={ctx:>6} (1 slot) -> {mib:7.1f} MiB ({mib / 1024:.2f} GiB)")

    print("\n=== 3. Prefill (TTFT) vs Decode (ITL): 8B FP16 na GPU 900 GB/s, 150 TFLOPS ===")
    kv_8k = oblicz_kv_cache_bajty(llama_8b, 8192, bajty_na_element=2, sloty=1)
    szacunek = oszacuj_prefill_i_decode(
        parametry_aktywne_b=8.0,
        bajty_na_parametr=2.0,
        tokeny_promptu=8192,
        kv_cache_bajty=kv_8k,
        efektywne_tflops_gpu=150.0,
        efektywna_przepustowosc_gb_s=900.0,
    )
    print(
        f"  Prompt 8192 tok -> TTFT={szacunek.ttft_ms:.1f} ms | "
        f"ITL={szacunek.itl_ms:.1f} ms/tok ({szacunek.decode_tok_na_s:.1f} tok/s)"
    )


if __name__ == "__main__":
    main()
