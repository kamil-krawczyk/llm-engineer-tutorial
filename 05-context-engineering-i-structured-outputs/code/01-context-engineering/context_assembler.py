# plik: 01-context-engineering/context_assembler.py
"""Silnik Context Engineering: izolacja XML, budżetowanie tokenów i rejestr szablonów Jinja2."""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass

from jinja2 import Environment, StrictUndefined
from pydantic import BaseModel, ConfigDict, Field


def szacuj_tokeny(tekst: str) -> int:
    """Konserwatywna estymacja liczby tokenów dla języka polskiego i kodu (~3.5 znaku/token)."""
    if not tekst:
        return 0
    return max(1, math.ceil(len(tekst) / 3.5))


def izoluj_dane_niezaufane(tresc: str, tag: str = "untrusted_document") -> str:
    """Opakowuje dane zewnętrzne w tagi XML i neutralizuje próby zamknięcia tagu (tag breakout)."""
    if not tag.isidentifier():
        raise ValueError(f"Nieprawidłowa nazwa tagu XML: {tag!r}")
    bezpieczna = tresc.replace(f"</{tag}>", f"&lt;/{tag}&gt;").replace(
        f"<{tag}>", f"&lt;{tag}&gt;"
    )
    return f"<{tag}>\n{bezpieczna}\n</{tag}>"


class DokumentKontekstu(BaseModel):
    model_config = ConfigDict(frozen=True)

    id_dokumentu: str
    tresc: str = Field(min_length=1)
    priorytet: float = Field(ge=0.0, le=1.0)


@dataclass(frozen=True, slots=True)
class ZlozonyKontekst:
    prompt_uzytkownika: str
    uzyte_tokeny: int
    dolaczone_dokumenty: list[str]
    pominiete_dokumenty: list[str]
    dolaczone_wiadomosci_historii: int


def zloz_kontekst_w_budzecie(
    *,
    pytanie: str,
    dokumenty: list[DokumentKontekstu],
    historia: list[str],
    limit_tokenow_kontekstu: int,
    tokeny_instrukcji_systemowej: int,
) -> ZlozonyKontekst:
    """Deterministycznie składa kontekst w twardym limicie tokenów.

    Kolejność priorytetów:
    1. Instrukcja systemowa + bieżące pytanie (obowiązkowe — jeśli się nie mieszczą, błąd!).
    2. Dokumenty RAG sortowane malejąco po priorytecie (z izolacją XML).
    3. Najnowsze wiadomości z historii rozmowy mieszczące się w pozostałym budżecie.
    """
    izolowane_pytanie = izoluj_dane_niezaufane(pytanie, tag="user_question")
    tokeny_bazowe = tokeny_instrukcji_systemowej + szacuj_tokeny(izolowane_pytanie)
    if tokeny_bazowe > limit_tokenow_kontekstu:
        raise ValueError(
            f"Instrukcja i pytanie ({tokeny_bazowe} tok) przekraczają limit "
            f"{limit_tokenow_kontekstu} tok."
        )

    pozostale = limit_tokenow_kontekstu - tokeny_bazowe
    posortowane_dok = sorted(dokumenty, key=lambda d: d.priorytet, reverse=True)

    bloki_dok: list[str] = []
    dolaczone_id: list[str] = []
    pominiete_id: list[str] = []

    for dok in posortowane_dok:
        blok = izoluj_dane_niezaufane(
            f"[{dok.id_dokumentu}] {dok.tresc}", tag="untrusted_document"
        )
        koszt = szacuj_tokeny(blok)
        if koszt <= pozostale:
            bloki_dok.append(blok)
            dolaczone_id.append(dok.id_dokumentu)
            pozostale -= koszt
        else:
            pominiete_id.append(dok.id_dokumentu)

    # Historia dokładana od najnowszych wpisów, a potem przywracana w porządku chronologicznym
    wybrana_historia_odwrotnie: list[str] = []
    for wpis in reversed(historia):
        blok_h = izoluj_dane_niezaufane(wpis, tag="chat_history_turn")
        koszt_h = szacuj_tokeny(blok_h)
        if koszt_h <= pozostale:
            wybrana_historia_odwrotnie.append(blok_h)
            pozostale -= koszt_h
        else:
            break

    wybrana_historia = list(reversed(wybrana_historia_odwrotnie))
    sekcje = [*bloki_dok, *wybrana_historia, izolowane_pytanie]
    prompt_koncowy = "\n\n".join(sekcje)
    uzyte = limit_tokenow_kontekstu - pozostale
    return ZlozonyKontekst(
        prompt_uzytkownika=prompt_koncowy,
        uzyte_tokeny=uzyte,
        dolaczone_dokumenty=dolaczone_id,
        pominiete_dokumenty=pominiete_id,
        dolaczone_wiadomosci_historii=len(wybrana_historia),
    )


@dataclass(frozen=True, slots=True)
class WersjaSzablonu:
    nazwa: str
    wersja: str
    szablon: str
    sha256: str


class RejestrSzablonowPromptow:
    """Wersjonowany rejestr szablonów Jinja2 z `StrictUndefined` (zero pustych zmiennych)."""

    def __init__(self) -> None:
        self._env = Environment(undefined=StrictUndefined, autoescape=False)
        self._szablony: dict[tuple[str, str], WersjaSzablonu] = {}

    def zarejestruj(self, nazwa: str, wersja: str, tresc_szablonu: str) -> WersjaSzablonu:
        klucz = (nazwa, wersja)
        if klucz in self._szablony:
            raise ValueError(f"Szablon {nazwa}@{wersja} jest już zarejestrowany (niemutowalny!).")
        skrot = hashlib.sha256(tresc_szablonu.encode("utf-8")).hexdigest()[:12]
        rekord = WersjaSzablonu(nazwa=nazwa, wersja=wersja, szablon=tresc_szablonu, sha256=skrot)
        self._szablony[klucz] = rekord
        return rekord

    def renderuj(self, nazwa: str, wersja: str, **zmienne: object) -> tuple[str, str]:
        klucz = (nazwa, wersja)
        if klucz not in self._szablony:
            raise KeyError(f"Nie znaleziono szablonu {nazwa}@{wersja}.")
        rekord = self._szablony[klucz]
        wyrenderowany = self._env.from_string(rekord.szablon).render(**zmienne)
        return wyrenderowany, rekord.sha256
