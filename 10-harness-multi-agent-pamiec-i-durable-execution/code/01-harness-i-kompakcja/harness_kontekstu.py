# plik: 01-harness-i-kompakcja/harness_kontekstu.py
"""Harness Engineering: Tool Output Offloading, Context Compaction i Progressive Disclosure."""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Literal


def szacuj_tokeny(tekst: str) -> int:
    if not tekst:
        return 0
    return max(1, math.ceil(len(tekst) / 3.5))


@dataclass(frozen=True, slots=True)
class ZdarzeniePetli:
    rola: Literal["user", "assistant", "tool", "compaction_summary"]
    tresc: str
    narzedzie: str | None = None


def zrzuc_duzy_wynik_narzedzia(
    wynik: str,
    katalog_artefaktow: Path,
    *,
    nazwa_narzedzia: str,
    max_znakow_inline: int = 400,
) -> str:
    """Offloading: duże wyniki narzędzi zapisuje jako artefakt zamiast zalewać okno kontekstu."""
    if len(wynik) <= max_znakow_inline:
        return wynik

    katalog_artefaktow.mkdir(parents=True, exist_ok=True)
    skrot = hashlib.sha256(wynik.encode("utf-8")).hexdigest()[:10]
    sciezka = katalog_artefaktow / f"{nazwa_narzedzia}_{skrot}.txt"
    sciezka.write_text(wynik, encoding="utf-8")

    poczatek = wynik[:160].replace("\n", " ")
    koniec = wynik[-120:].replace("\n", " ")
    return (
        f"[OFFLOADED_ARTIFACT path={sciezka.name} chars={len(wynik)}]\n"
        f"Początek: {poczatek}\n...\nKoniec: {koniec}\n"
        f"Użyj narzędzia `odczytaj_artefakt('{sciezka.name}', start, limit)` jeśli potrzebujesz "
        f"szczegółów."
    )


def kompaktuj_historie_agenta(
    historia: list[ZdarzeniePetli],
    *,
    limit_tokenow: int,
    zachowaj_ostatnie: int = 3,
) -> tuple[list[ZdarzeniePetli], bool]:
    """Kompakcja kontekstu: streszcza starsze tury narzędziowe, zachowując świeży ogon rozmowy."""
    suma_tokenow = sum(szacuj_tokeny(z.tresc) for z in historia)
    if suma_tokenow <= limit_tokenow or len(historia) <= zachowaj_ostatnie:
        return list(historia), False

    starsze = historia[:-zachowaj_ostatnie]
    swieze = historia[-zachowaj_ostatnie:]

    fakty: list[str] = []
    for z in starsze:
        etykieta = f"{z.rola}({z.narzedzie})" if z.narzedzie else z.rola
        skrot = z.tresc.replace("\n", " ")[:90]
        fakty.append(f"- {etykieta}: {skrot}")

    podsumowanie = ZdarzeniePetli(
        rola="compaction_summary",
        tresc=(
            f"[KOMPAKCJA {len(starsze)} starszych zdarzeń]\n"
            + "\n".join(fakty)
        ),
    )
    return [podsumowanie, *swieze], True


@dataclass(frozen=True, slots=True)
class DefinicjaNarzedziaSkrocona:
    nazwa: str
    grupa: str
    krotki_opis: str
    pelny_schemat_json: str


class RejestrProgressiveDisclosure:
    """Ładuje pełne schematy JSON narzędzi tylko dla aktywnej grupy (oszczędność 60-85% tokenów)."""

    def __init__(self, narzedzia: list[DefinicjaNarzedziaSkrocona]) -> None:
        self._narzedzia = narzedzia

    def pobierz_katalog_grup(self) -> dict[str, list[str]]:
        grupy: dict[str, list[str]] = {}
        for n in self._narzedzia:
            grupy.setdefault(n.grupa, []).append(f"{n.nazwa}: {n.krotki_opis}")
        return grupy

    def zaladuj_schematy_dla_grup(self, aktywne_grupy: set[str]) -> list[str]:
        return [n.pelny_schemat_json for n in self._narzedzia if n.grupa in aktywne_grupy]
