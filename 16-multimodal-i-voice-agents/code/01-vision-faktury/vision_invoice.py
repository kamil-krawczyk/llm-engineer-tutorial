# plik: 01-vision-faktury/vision_invoice.py
"""Kalkulator tokenów kafelkowania Vision oraz walidator faktury (Decimal + sumy kontrolne)."""

from __future__ import annotations

import math
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, model_validator


def policz_tokeny_obrazu_openai(
    szerokosc_px: int,
    wysokosc_px: int,
    detail: Literal["low", "high"] = "high",
) -> int:
    """Oblicza liczbę tokenów wizualnych dla kafelków 512x512 (rozliczanie OpenAI Vision)."""
    if szerokosc_px <= 0 or wysokosc_px <= 0:
        raise ValueError("Wymiary obrazu muszą być dodatnie.")
    if detail == "low":
        return 85

    w, h = float(szerokosc_px), float(wysokosc_px)
    if max(w, h) > 2048:
        skala = 2048.0 / max(w, h)
        w, h = w * skala, h * skala
    if min(w, h) > 768:
        skala = 768.0 / min(w, h)
        w, h = w * skala, h * skala

    kafelki_x = math.ceil(w / 512.0)
    kafelki_y = math.ceil(h / 512.0)
    return 85 + 170 * (kafelki_x * kafelki_y)


class PozycjaFaktury(BaseModel):
    nazwa: str = Field(min_length=1)
    netto: Decimal = Field(ge=Decimal("0"))
    stawka_vat_procent: Literal[0, 5, 8, 23]
    brutto: Decimal = Field(ge=Decimal("0"))

    @model_validator(mode="after")
    def sprawdz_arytmetyke_pozycji(self) -> PozycjaFaktury:
        oczekiwane_brutto = self.netto * (Decimal("1") + Decimal(self.stawka_vat_procent) / 100)
        if abs(oczekiwane_brutto - self.brutto) > Decimal("0.02"):
            raise ValueError(
                f"Błąd OCR/Vision w pozycji '{self.nazwa}': "
                f"netto {self.netto} + {self.stawka_vat_procent}% VAT != brutto {self.brutto}."
            )
        return self


class FakturaVision(BaseModel):
    """Struktura faktury wyekstrahowanej przez Vision LLM z twardą weryfikacją sum kontrolnych."""

    numer_faktury: str = Field(min_length=3)
    pozycje: list[PozycjaFaktury] = Field(min_length=1)
    suma_netto: Decimal
    suma_vat: Decimal
    suma_brutto: Decimal

    @model_validator(mode="after")
    def sprawdz_sumy_kontrolne_faktury(self) -> FakturaVision:
        wyliczone_netto = sum((p.netto for p in self.pozycje), Decimal("0"))
        if abs(wyliczone_netto - self.suma_netto) > Decimal("0.02"):
            raise ValueError(
                f"Suma pozycji netto ({wyliczone_netto}) != suma_netto ({self.suma_netto})."
            )
        if abs((self.suma_netto + self.suma_vat) - self.suma_brutto) > Decimal("0.02"):
            raise ValueError(
                f"suma_netto ({self.suma_netto}) + suma_vat ({self.suma_vat}) "
                f"!= suma_brutto ({self.suma_brutto})."
            )
        return self
