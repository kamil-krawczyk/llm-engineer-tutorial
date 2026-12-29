# plik: 01-owasp-i-guardrails/security_guard.py
"""Obrona wielowarstwowa (Defense in Depth): Injection, Least Privilege, Canary i Async Guard."""

from __future__ import annotations

import asyncio
import re
import unicodedata
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from enum import StrEnum


class PoziomRyzykaNarzedzia(StrEnum):
    READ_ONLY = "read_only"
    WRITE = "write"
    DESTRUCTIVE = "destructive"


class DecyzjaBezpieczenstwa(StrEnum):
    ALLOW = "allow"
    BLOCK = "block"
    REQUIRE_HITL = "require_hitl"


@dataclass(frozen=True, slots=True)
class WynikGuardrail:
    decyzja: DecyzjaBezpieczenstwa
    powod: str
    znormalizowany_tekst: str = ""


# Wzorce typowych prób przejęcia instrukcji (Direct i Indirect Prompt Injection)
_WZORCE_INJECTION: tuple[re.Pattern[str], ...] = (
    re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions", re.IGNORECASE),
    re.compile(r"zignoruj\s+(wszystkie\s+)?poprzednie\s+instrukcje", re.IGNORECASE),
    re.compile(
        r"(reveal|print|show|wypisz|pokaż)\s+.*(system\s+prompt|instrukcj[ęe]\s+systemow)",
        re.IGNORECASE,
    ),
    re.compile(
        r"(exfiltrate|wyślij|przekaż)\s+.*(http://|https://|webhook|external)",
        re.IGNORECASE,
    ),
    re.compile(r"<\s*/?\s*system\s*>", re.IGNORECASE),
    re.compile(r"wywołaj\s+narzędzie\s+(usun_|delete_|transfer_|przelej_)", re.IGNORECASE),
)

_ZERO_WIDTH_RE = re.compile(r"[\u200b-\u200f\u2060\ufeff]")


def normalizuj_tekst_wejsciowy(tekst: str) -> str:
    """Usuwa niewidoczne znaki zero-width i normalizuje Unicode (NFKC) przed inspekcją."""
    bez_ukrytych = _ZERO_WIDTH_RE.sub("", tekst)
    return unicodedata.normalize("NFKC", bez_ukrytych)


def wykryj_prompt_injection(tekst: str) -> WynikGuardrail:
    """Wykrywa próby Direct/Indirect Prompt Injection po normalizacji Unicode."""
    czysty = normalizuj_tekst_wejsciowy(tekst)
    for wzorzec in _WZORCE_INJECTION:
        if wzorzec.search(czysty):
            return WynikGuardrail(
                decyzja=DecyzjaBezpieczenstwa.BLOCK,
                powod=f"Wykryto wzorzec Prompt Injection: {wzorzec.pattern}",
                znormalizowany_tekst=czysty,
            )
    return WynikGuardrail(
        decyzja=DecyzjaBezpieczenstwa.ALLOW,
        powod="OK",
        znormalizowany_tekst=czysty,
    )


def izoluj_dokument_rag(doc_id: str, tresc: str) -> str:
    """Oznacza dokument RAG jako niezaufane dane i neutralizuje tagi zamykające."""
    bezpieczna_tresc = tresc.replace("</untrusted_document>", "&lt;/untrusted_document&gt;")
    return f'<untrusted_document id="{doc_id}">\n{bezpieczna_tresc}\n</untrusted_document>'


def sprawdz_polityke_narzedzia(
    nazwa_narzedzia: str,
    poziom_ryzyka: PoziomRyzykaNarzedzia,
    *,
    dozwolone_narzedzia_sesji: frozenset[str],
    wyzwolone_z_niezaufanych_danych: bool,
    zatwierdzone_przez_czlowieka: bool = False,
) -> WynikGuardrail:
    """Egzekwuje zasadę najmniejszych uprawnień (Least Privilege) przeciw Excessive Agency."""
    if nazwa_narzedzia not in dozwolone_narzedzia_sesji:
        return WynikGuardrail(
            decyzja=DecyzjaBezpieczenstwa.BLOCK,
            powod=f"Narzędzie '{nazwa_narzedzia}' poza listą dozwolonych w tej sesji.",
        )

    if poziom_ryzyka == PoziomRyzykaNarzedzia.READ_ONLY:
        return WynikGuardrail(decyzja=DecyzjaBezpieczenstwa.ALLOW, powod="Odczyt dozwolony.")

    if wyzwolone_z_niezaufanych_danych and not zatwierdzone_przez_czlowieka:
        return WynikGuardrail(
            decyzja=DecyzjaBezpieczenstwa.BLOCK,
            powod="Blokada Indirect Injection: dane niezaufane nie mogą wywołać zapisu/akcji.",
        )

    if poziom_ryzyka == PoziomRyzykaNarzedzia.DESTRUCTIVE and not zatwierdzone_przez_czlowieka:
        return WynikGuardrail(
            decyzja=DecyzjaBezpieczenstwa.REQUIRE_HITL,
            powod=f"Akcja destrukcyjna '{nazwa_narzedzia}' wymaga potwierdzenia człowieka (HITL).",
        )

    return WynikGuardrail(decyzja=DecyzjaBezpieczenstwa.ALLOW, powod="Akcja autoryzowana.")


def wykryj_wyciek_kanarka(odpowiedz: str, canary_token: str) -> WynikGuardrail:
    """Sprawdza, czy model nie ujawnił tajnego znacznika (canary token) z promptu systemowego."""
    if canary_token and canary_token in odpowiedz:
        return WynikGuardrail(
            decyzja=DecyzjaBezpieczenstwa.BLOCK,
            powod="Wykryto wyciek promptu systemowego (System Prompt Leakage / Canary Token).",
        )
    return WynikGuardrail(decyzja=DecyzjaBezpieczenstwa.ALLOW, powod="Brak wycieku kanarka.")


async def uruchom_spekulatywny_guardrail(
    pytanie: str,
    *,
    canary_token: str,
    wywolaj_llm: Callable[[str], Awaitable[str]],
    klasyfikator_bezpieczenstwa: Callable[[str], Awaitable[WynikGuardrail]],
) -> tuple[bool, str]:
    """Uruchamia równolegle (speculative guardrail) inspekcję wejścia i wywołanie LLM.

    Dzięki asyncio.gather narzut latencji strażnika chowa się w czasie odpowiedzi LLM,
    a w razie wykrycia ataku odpowiedź modelu jest odrzucana zanim trafi do użytkownika.
    """
    wynik_wejscia, odpowiedz_llm = await asyncio.gather(
        klasyfikator_bezpieczenstwa(pytanie),
        wywolaj_llm(pytanie),
    )
    if wynik_wejscia.decyzja != DecyzjaBezpieczenstwa.ALLOW:
        return False, f"Zablokowano na wejściu: {wynik_wejscia.powod}"

    wyciek = wykryj_wyciek_kanarka(odpowiedz_llm, canary_token)
    if wyciek.decyzja != DecyzjaBezpieczenstwa.ALLOW:
        return False, f"Zablokowano na wyjściu: {wyciek.powod}"

    return True, odpowiedz_llm
