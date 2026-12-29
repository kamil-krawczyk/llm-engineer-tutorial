# plik: 02-pii-vault/pii_vault.py
"""PII Redaction & Vault: anonimizacja PESEL, NIP, kart (Luhn) i e-maili z odtwarzaniem."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_EMAIL_RE = re.compile(r"\b[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}\b")
_PESEL_CANDIDATE_RE = re.compile(r"\b\d{11}\b")
_NIP_CANDIDATE_RE = re.compile(r"\b(?:\d{3}-\d{3}-\d{2}-\d{2}|\d{3}-\d{2}-\d{2}-\d{3}|\d{10})\b")
_CARD_CANDIDATE_RE = re.compile(r"\b(?:\d[ -]?){13,19}\b")


def poprawny_pesel(numer: str) -> bool:
    """Weryfikuje 11-cyfrowy numer PESEL polską sumą kontrolną."""
    if len(numer) != 11 or not numer.isdigit():
        return False
    wagi = (1, 3, 7, 9, 1, 3, 7, 9, 1, 3)
    suma = sum(int(cyfra) * waga for cyfra, waga in zip(numer[:10], wagi, strict=True))
    kontrolna = (10 - (suma % 10)) % 10
    return kontrolna == int(numer[10])


def poprawny_nip(numer: str) -> bool:
    """Weryfikuje 10-cyfrowy polski NIP (po usunięciu myślników) sumą kontrolną mod 11."""
    cyfry = numer.replace("-", "")
    if len(cyfry) != 10 or not cyfry.isdigit():
        return False
    wagi = (6, 5, 7, 2, 3, 4, 5, 6, 7)
    suma = sum(int(c) * w for c, w in zip(cyfry[:9], wagi, strict=True))
    kontrolna = suma % 11
    return kontrolna != 10 and kontrolna == int(cyfry[9])


def poprawna_karta_luhn(numer: str) -> bool:
    """Weryfikuje numer karty płatniczej (13-19 cyfr) algorytmem Luhna."""
    cyfry = [int(c) for c in numer if c.isdigit()]
    if not (13 <= len(cyfry) <= 19):
        return False
    suma = 0
    for indeks, cyfra in enumerate(reversed(cyfry)):
        if indeks % 2 == 1:
            podwojona = cyfra * 2
            suma += podwojona - 9 if podwojona > 9 else podwojona
        else:
            suma += cyfra
    return suma % 10 == 0


@dataclass(slots=True)
class PIIVault:
    """Sejf mapujący wrażliwe dane na deterministyczne tokeny zastępcze w ramach jednej sesji."""

    _token_do_wartosci: dict[str, str] = field(default_factory=dict)
    _wartosc_do_tokenu: dict[str, str] = field(default_factory=dict)
    _liczniki: dict[str, int] = field(default_factory=dict)

    def _zarejestruj(self, typ: str, oryginal: str) -> str:
        klucz = f"{typ}:{oryginal}"
        if klucz in self._wartosc_do_tokenu:
            return self._wartosc_do_tokenu[klucz]
        numer = self._liczniki.get(typ, 0) + 1
        self._liczniki[typ] = numer
        token = f"<PII_{typ}_{numer}>"
        self._wartosc_do_tokenu[klucz] = token
        self._token_do_wartosci[token] = oryginal
        return token

    def zanonimizuj(self, tekst: str) -> str:
        """Zastępuje wykryte dane PII (karta, PESEL, NIP, e-mail) bezpiecznymi tokenami."""

        def zamien_karte(m: re.Match[str]) -> str:
            wartosc = m.group(0).strip()
            return self._zarejestruj("CARD", wartosc) if poprawna_karta_luhn(wartosc) else wartosc

        def zamien_pesel(m: re.Match[str]) -> str:
            wartosc = m.group(0)
            return self._zarejestruj("PESEL", wartosc) if poprawny_pesel(wartosc) else wartosc

        def zamien_nip(m: re.Match[str]) -> str:
            wartosc = m.group(0)
            return self._zarejestruj("NIP", wartosc) if poprawny_nip(wartosc) else wartosc

        def zamien_email(m: re.Match[str]) -> str:
            return self._zarejestruj("EMAIL", m.group(0))

        # Kolejność ma znaczenie: najpierw karty (13-19 cyfr), potem PESEL (11), NIP (10)
        wynik = _CARD_CANDIDATE_RE.sub(zamien_karte, tekst)
        wynik = _PESEL_CANDIDATE_RE.sub(zamien_pesel, wynik)
        wynik = _NIP_CANDIDATE_RE.sub(zamien_nip, wynik)
        wynik = _EMAIL_RE.sub(zamien_email, wynik)
        return wynik

    def odtworz(self, tekst: str) -> str:
        """Odtwarza oryginalne wartości PII dla uprawnionego odbiorcy końcowego."""
        wynik = tekst
        for token, oryginal in self._token_do_wartosci.items():
            wynik = wynik.replace(token, oryginal)
        return wynik

    @property
    def liczba_wykrytych(self) -> int:
        return len(self._token_do_wartosci)
