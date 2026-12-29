# plik: 02-pii-vault/test_pii_vault.py
"""Testy walidatorów sum kontrolnych (PESEL, NIP, Luhn) oraz sejfu PIIVault."""

from __future__ import annotations

import pytest

from pii_vault import PIIVault, poprawna_karta_luhn, poprawny_nip, poprawny_pesel

# Syntetyczne, wygenerowane numery z poprawną sumą kontrolną (nie należą do prawdziwych osób/firm)
SYNTETYCZNY_PESEL = "90010112349"
SYNTETYCZNY_NIP = "123-456-32-18"
SYNTETYCZNA_KARTA = "4111 1111 1111 1111"


def test_walidacja_sum_kontrolnych_pesel_nip_luhn() -> None:
    assert poprawny_pesel(SYNTETYCZNY_PESEL) is True
    assert poprawny_pesel("90010112340") is False  # błędna cyfra kontrolna
    assert poprawny_nip(SYNTETYCZNY_NIP) is True
    assert poprawny_nip("123-456-32-19") is False
    assert poprawna_karta_luhn(SYNTETYCZNA_KARTA) is True
    assert poprawna_karta_luhn("4111 1111 1111 1112") is False


def test_pii_vault_maskuje_i_deterministycznie_odtwarza_wszystkie_typy() -> None:
    vault = PIIVault()
    wejscie = (
        f"Klient PESEL {SYNTETYCZNY_PESEL}, NIP {SYNTETYCZNY_NIP}, "
        f"karta {SYNTETYCZNA_KARTA}, kontakt jan.kowalski@example.com."
    )
    zanonimizowane = vault.zanonimizuj(wejscie)

    # Żadna wrażliwa wartość nie ma prawa opuścić naszego serwera do API LLM!
    assert SYNTETYCZNY_PESEL not in zanonimizowane
    assert SYNTETYCZNY_NIP not in zanonimizowane
    assert SYNTETYCZNA_KARTA not in zanonimizowane
    assert "jan.kowalski@example.com" not in zanonimizowane
    assert vault.liczba_wykrytych == 4

    # Symulacja odpowiedzi z LLM operującej wyłącznie na tokenach zastępczych
    odpowiedz_llm = "Potwierdzono zlecenie dla <PII_PESEL_1>, wyślij kopię na <PII_EMAIL_1>."
    odtworzone = vault.odtworz(odpowiedz_llm)
    assert SYNTETYCZNY_PESEL in odtworzone
    assert "jan.kowalski@example.com" in odtworzone


def test_pii_vault_nie_maskuje_falszywych_alarmow_bez_sumy_kontrolnej() -> None:
    vault = PIIVault()
    tekst = "Numer zamówienia 90010112340 oraz identyfikator partii 1234563219."
    wynik = vault.zanonimizuj(tekst)
    assert wynik == tekst
    assert vault.liczba_wykrytych == 0


@pytest.mark.parametrize("powtorzenia", [2, 3])
def test_powtarzajacy_sie_email_dostaje_ten_sam_token(powtorzenia: int) -> None:
    vault = PIIVault()
    tekst = " ".join(["biuro@example.org"] * powtorzenia)
    wynik = vault.zanonimizuj(tekst)
    assert wynik.count("<PII_EMAIL_1>") == powtorzenia
    assert vault.liczba_wykrytych == 1


@pytest.mark.parametrize(
    "wariant_nip",
    ["1234563218", "123-456-32-18", "123-45-63-218"],
)
def test_pii_vault_obsluguje_rozne_formaty_nip(wariant_nip: str) -> None:
    vault = PIIVault()
    wynik = vault.zanonimizuj(f"Faktura dla NIP {wariant_nip}.")
    assert wariant_nip not in wynik
    assert "<PII_NIP_1>" in wynik
    assert vault.odtworz(wynik) == f"Faktura dla NIP {wariant_nip}."
