# plik: 01-destylacja-i-dataset/distillation_pipeline.py
"""Ekonomia destylacji (Frontier -> Student), deduplikacja i detekcja data leakage."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class RaportEkonomiiDestylacji:
    koszt_jednorazowy_usd: float
    koszt_miesieczny_nauczyciela_usd: float
    koszt_miesieczny_ucznia_usd: float
    oszczednosc_miesieczna_usd: float
    mnoznik_redukcji_kosztu: float
    dni_do_zwrotu: float


def policz_oplacalnosc_destylacji(
    *,
    zapytan_dziennie: int,
    sr_tokenow_in: int,
    sr_tokenow_out: int,
    cena_in_nauczyciel_1m: float,
    cena_out_nauczyciel_1m: float,
    cena_in_uczen_1m: float,
    cena_out_uczen_1m: float,
    liczba_przykladow_treningowych: int = 1000,
    koszt_treningu_gpu_usd: float = 25.0,
) -> RaportEkonomiiDestylacji:
    """Porównuje miesięczny koszt inferencji Frontier vs zdystylowanego ucznia i liczy ROI."""
    if zapytan_dziennie <= 0:
        raise ValueError("Liczba zapytań dziennie musi być dodatnia.")

    koszt_1_nauczyciel = (
        (sr_tokenow_in / 1_000_000) * cena_in_nauczyciel_1m
        + (sr_tokenow_out / 1_000_000) * cena_out_nauczyciel_1m
    )
    koszt_1_uczen = (
        (sr_tokenow_in / 1_000_000) * cena_in_uczen_1m
        + (sr_tokenow_out / 1_000_000) * cena_out_uczen_1m
    )

    koszt_generacji_danych = liczba_przykladow_treningowych * koszt_1_nauczyciel
    koszt_jednorazowy = round(koszt_generacji_danych + koszt_treningu_gpu_usd, 2)

    mies_nauczyciel = round(zapytan_dziennie * 30 * koszt_1_nauczyciel, 2)
    mies_uczen = round(zapytan_dziennie * 30 * koszt_1_uczen, 2)
    oszczednosc = round(mies_nauczyciel - mies_uczen, 2)
    mnoznik = round(mies_nauczyciel / mies_uczen, 2) if mies_uczen > 0 else 0.0

    dzienna_oszczednosc = (mies_nauczyciel - mies_uczen) / 30.0
    dni_zwrotu = (
        round(koszt_jednorazowy / dzienna_oszczednosc, 1)
        if dzienna_oszczednosc > 0
        else float("inf")
    )

    return RaportEkonomiiDestylacji(
        koszt_jednorazowy_usd=koszt_jednorazowy,
        koszt_miesieczny_nauczyciela_usd=mies_nauczyciel,
        koszt_miesieczny_ucznia_usd=mies_uczen,
        oszczednosc_miesieczna_usd=oszczednosc,
        mnoznik_redukcji_kosztu=mnoznik,
        dni_do_zwrotu=dni_zwrotu,
    )


@dataclass(frozen=True, slots=True)
class PrzykladSyntetyczny:
    prompt: str
    odpowiedz_json: str


_WHITESPACE_RE = re.compile(r"\s+")


def normalizuj_tekst(tekst: str) -> str:
    return _WHITESPACE_RE.sub(" ", tekst.strip().lower())


def filtruj_i_deduplikuj(
    przyklady: list[PrzykladSyntetyczny],
    *,
    wymagane_klucze_json: frozenset[str],
) -> list[PrzykladSyntetyczny]:
    """Odrzuca przykłady z błędnym JSON/brakiem kluczy oraz duplikaty po znormalizowanym hashu."""
    wynik: list[PrzykladSyntetyczny] = []
    widziane_hashe: set[str] = set()

    for p in przyklady:
        try:
            dane = json.loads(p.odpowiedz_json)
        except json.JSONDecodeError:
            continue
        if not isinstance(dane, dict) or not wymagane_klucze_json.issubset(dane.keys()):
            continue

        skrot = hashlib.sha256(normalizuj_tekst(p.prompt).encode("utf-8")).hexdigest()
        if skrot in widziane_hashe:
            continue
        widziane_hashe.add(skrot)
        wynik.append(p)
    return wynik


def _trigramy_slow(tekst: str) -> set[tuple[str, ...]]:
    slowa = normalizuj_tekst(tekst).split()
    if len(slowa) < 3:
        return {tuple(slowa)}
    return {tuple(slowa[i : i + 3]) for i in range(len(slowa) - 2)}


def wykryj_data_leakage(
    train_prompty: list[str],
    eval_prompty: list[str],
    *,
    prog_jaccard: float = 0.65,
) -> list[tuple[int, int, float]]:
    """Wykrywa wyciek danych (exact match i bliskie parafrazy 3-gramowe) między train a eval."""
    wycieki: list[tuple[int, int, float]] = []
    zbiory_train = [_trigramy_slow(t) for t in train_prompty]

    for idx_eval, tekst_eval in enumerate(eval_prompty):
        zbior_eval = _trigramy_slow(tekst_eval)
        for idx_train, zbior_train in enumerate(zbiory_train):
            suma = len(zbior_eval | zbior_train)
            podobienstwo = len(zbior_eval & zbior_train) / suma if suma > 0 else 0.0
            if podobienstwo >= prog_jaccard:
                wycieki.append((idx_train, idx_eval, round(podobienstwo, 3)))
    return wycieki
