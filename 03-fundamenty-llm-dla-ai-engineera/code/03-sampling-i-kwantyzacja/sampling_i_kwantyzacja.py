# plik: 03-sampling-i-kwantyzacja/sampling_i_kwantyzacja.py
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray


@dataclass(frozen=True, slots=True)
class Kandydat:
    """Pojedynczy token kandydujący z surowym logitem i prawdopodobieństwem."""

    token: str
    logit: float
    prob: float = 0.0


def zastosuj_repeat_penalty(
    kandydaci: list[Kandydat],
    powtorzone: set[str],
    kara: float,
) -> list[Kandydat]:
    """Obniża logity powtórzonych tokenów (dodatnie dzieli, ujemne mnoży przez karę)."""
    if kara <= 0.0:
        raise ValueError(f"kara musi być > 0, otrzymano {kara}")
    if kara == 1.0 or not powtorzone:
        return list(kandydaci)
    wynik: list[Kandydat] = []
    for k in kandydaci:
        if k.token not in powtorzone:
            wynik.append(k)
            continue
        nowy_logit = k.logit / kara if k.logit > 0 else k.logit * kara
        wynik.append(Kandydat(token=k.token, logit=nowy_logit, prob=k.prob))
    return wynik


def maskuj_logity_dozwolone(
    kandydaci: list[Kandydat],
    dozwolone_tokeny: set[str],
) -> list[Kandydat]:
    """Constrained Decoding: ustawia -inf wszystkim tokenom naruszającym schemat/gramatykę.

    To dokładnie ten mechanizm stoi pod spodem 100% niezawodnych Structured Outputs:
    przed wywołaniem softmax silnik zeruje szanse niedozwolonych kontynuacji.
    """
    if not any(k.token in dozwolone_tokeny for k in kandydaci):
        raise ValueError("Żaden kandydat nie należy do zbioru dozwolonych tokenów")
    return [
        k if k.token in dozwolone_tokeny else Kandydat(token=k.token, logit=-math.inf, prob=0.0)
        for k in kandydaci
    ]


def softmax_z_temperatura(kandydaci: list[Kandydat], temperatura: float) -> list[Kandydat]:
    """Zamienia logity na rozkład prawdopodobieństw z uwzględnieniem temperatury."""
    if not kandydaci:
        raise ValueError("Lista kandydatów nie może być pusta")
    if temperatura < 0.0:
        raise ValueError("Temperatura nie może być ujemna")
    if temperatura == 0.0:
        najlepszy_idx = max(range(len(kandydaci)), key=lambda i: kandydaci[i].logit)
        return [
            Kandydat(token=k.token, logit=k.logit, prob=1.0 if i == najlepszy_idx else 0.0)
            for i, k in enumerate(kandydaci)
        ]

    skalowane = [k.logit / temperatura for k in kandydaci]
    maks = max(skalowane)
    if math.isinf(maks) and maks < 0:
        raise ValueError("Wszystkie logity zostały zamaskowane (-inf)")

    eksp = [0.0 if math.isinf(s) and s < 0 else math.exp(s - maks) for s in skalowane]
    suma = sum(eksp)
    return [
        Kandydat(token=k.token, logit=k.logit, prob=e / suma)
        for k, e in zip(kandydaci, eksp, strict=True)
    ]


def _sortuj_i_renormalizuj(kandydaci: list[Kandydat]) -> list[Kandydat]:
    posortowane = sorted(kandydaci, key=lambda k: k.prob, reverse=True)
    suma = sum(k.prob for k in posortowane)
    if suma <= 0.0:
        return posortowane
    return [Kandydat(token=k.token, logit=k.logit, prob=k.prob / suma) for k in posortowane]


def filtr_top_k(kandydaci: list[Kandydat], k: int) -> list[Kandydat]:
    posortowane = _sortuj_i_renormalizuj(kandydaci)
    if k <= 0 or k >= len(posortowane):
        return posortowane
    return _sortuj_i_renormalizuj(posortowane[:k])


def filtr_top_p(kandydaci: list[Kandydat], p: float) -> list[Kandydat]:
    posortowane = _sortuj_i_renormalizuj(kandydaci)
    if p >= 1.0 or not posortowane:
        return posortowane
    if p <= 0.0:
        return _sortuj_i_renormalizuj(posortowane[:1])
    wybrane: list[Kandydat] = []
    suma = 0.0
    for item in posortowane:
        wybrane.append(item)
        suma += item.prob
        if suma >= p:
            break
    return _sortuj_i_renormalizuj(wybrane)


def filtr_min_p(kandydaci: list[Kandydat], min_p: float) -> list[Kandydat]:
    posortowane = _sortuj_i_renormalizuj(kandydaci)
    if min_p <= 0.0 or not posortowane:
        return posortowane
    prog = min_p * posortowane[0].prob
    wybrane = [item for item in posortowane if item.prob >= prog]
    return _sortuj_i_renormalizuj(wybrane or posortowane[:1])


def zademonstruj_nielacznosc_fp16() -> tuple[float, float]:
    """Pokazuje, że (a + b) + c != a + (b + c) w arytmetyce FP16.

    Gdy na GPU zmienia się rozmiar batcha, zmienia się kolejność redukcji sum
    w mnożeniu macierzy FP16/BF16 — co przy niemal równych logitach potrafi
    zmienić wybrany token nawet przy temperature=0.
    """
    a = np.float16(1.0)
    b = np.float16(0.0004)
    c = np.float16(0.0004)
    lewo = float((a + b) + c)
    prawo = float(a + (b + c))
    return lewo, prawo


@dataclass(frozen=True, slots=True)
class WynikKwantyzacjiBloku:
    """Błąd odtworzenia bloku wag po kwantyzacji symetrycznej."""

    bity: int
    skala: float
    blad_sredni_mae: float
    blad_maksymalny: float


def kwantyzuj_blok_symetrycznie(
    wagi: NDArray[np.float64],
    bity: int,
) -> WynikKwantyzacjiBloku:
    """Kwantyzacja symetryczna bloku wag do liczby całkowitej ze znakiem (np. INT8 / INT4)."""
    if bity not in (4, 8):
        raise ValueError("Obsługiwane szerokości bitowe to 4 i 8")
    qmax = (1 << (bity - 1)) - 1  # 7 dla INT4, 127 dla INT8
    maks_abs = float(np.max(np.abs(wagi)))
    if maks_abs == 0.0:
        return WynikKwantyzacjiBloku(bity=bity, skala=1.0, blad_sredni_mae=0.0, blad_maksymalny=0.0)
    skala = maks_abs / qmax
    skwantyzowane = np.clip(np.round(wagi / skala), -qmax, qmax)
    odtworzone = skwantyzowane * skala
    roznice = np.abs(wagi - odtworzone)
    return WynikKwantyzacjiBloku(
        bity=bity,
        skala=skala,
        blad_sredni_mae=float(np.mean(roznice)),
        blad_maksymalny=float(np.max(roznice)),
    )


@dataclass(frozen=True, slots=True)
class ProfilKwantyzacjiVRAM:
    """Zapotrzebowanie na VRAM i sufit szybkości generowania dla danej precyzji."""

    format_wag: str
    vram_wag_gib: float
    min_gpu_80gb: int
    sufit_tok_na_s_h100: float


def porownaj_kwantyzacje_vram(
    parametry_b: float,
    przepustowosc_h100_gb_s: float = 3350.0,
) -> list[ProfilKwantyzacjiVRAM]:
    """Porównuje FP16, FP8 i INT4 (z narzutem skali ~10%) dla modelu o podanej liczbie mld wag."""
    if parametry_b <= 0.0:
        raise ValueError("parametry_b musi być > 0")
    formaty = [
        ("FP16 / BF16", 2.0),
        ("FP8 / INT8 ", 1.05),
        ("INT4 (AWQ) ", 0.55),
    ]
    wyniki: list[ProfilKwantyzacjiVRAM] = []
    for nazwa, bajty_na_param in formaty:
        bajty = parametry_b * 1e9 * bajty_na_param
        vram_gib = bajty / (1024**3)
        # Rezerwujemy ~25% VRAM GPU na KV Cache i aktywacje -> efektywnie 60 GiB/GPU na wagi.
        min_gpu = max(1, math.ceil(vram_gib / 60.0))
        sufit_tps = (przepustowosc_h100_gb_s * min_gpu * 1e9) / bajty
        wyniki.append(
            ProfilKwantyzacjiVRAM(
                format_wag=nazwa,
                vram_wag_gib=vram_gib,
                min_gpu_80gb=min_gpu,
                sufit_tok_na_s_h100=sufit_tps,
            )
        )
    return wyniki


def main() -> None:
    bazowe = [
        Kandydat("NIP", 4.2),
        Kandydat("konta", 3.5),
        Kandydat("zamówienia", 2.1),
        Kandydat("telefonu", 0.8),
        Kandydat("smoka", -1.5),
    ]
    print("=== 1. Sampling (T=1.0 -> filtry) ===")
    r1 = softmax_z_temperatura(bazowe, 1.0)
    print("  Bazowy:", ", ".join(f"{k.token}={k.prob * 100:.1f}%" for k in r1))
    po_min_p = filtr_min_p(r1, 0.05)
    print("  min_p=0.05:", ", ".join(f"{k.token}={k.prob * 100:.1f}%" for k in po_min_p))

    print("\n=== 2. Constrained Decoding (maskowanie logitów pod enum JSON) ===")
    kandydaci_enum = [
        Kandydat('"może"', 5.0),
        Kandydat('"ok"', 3.2),
        Kandydat('"error"', 2.5),
    ]
    zamaskowane = maskuj_logity_dozwolone(kandydaci_enum, {'"ok"', '"error"'})
    po_masce = softmax_z_temperatura(zamaskowane, 1.0)
    print("  Po masce:", ", ".join(f"{k.token}={k.prob * 100:.1f}%" for k in po_masce))

    lewo, prawo = zademonstruj_nielacznosc_fp16()
    print(f"\n=== 3. Niełączność FP16 ===\n  (a+b)+c = {lewo:.6f}  vs  a+(b+c) = {prawo:.6f}")

    print("\n=== 4. Kwantyzacja modelu 70B na GPU 80 GB (H100) ===")
    for p in porownaj_kwantyzacje_vram(70.0):
        print(
            f"  {p.format_wag} | VRAM wag={p.vram_wag_gib:6.1f} GiB | "
            f"min GPU 80GB={p.min_gpu_80gb} | sufit={p.sufit_tok_na_s_h100:5.1f} tok/s"
        )


if __name__ == "__main__":
    main()
