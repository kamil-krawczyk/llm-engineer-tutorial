# plik: 01-vision-faktury/test_vision_invoice.py
"""Testy kalkulatora tokenów Vision oraz deterministycznej weryfikacji sum kontrolnych faktury."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from vision_invoice import FakturaVision, policz_tokeny_obrazu_openai


def test_kalkulator_tokenow_obrazu_liczy_low_i_high_detail() -> None:
    assert policz_tokeny_obrazu_openai(2480, 3508, detail="low") == 85
    # Skany A4 (2480x3508): po skalowaniu krótszy bok 768 -> 768x1086 -> 2x3 = 6 kafelków
    # 85 + 6 * 170 = 1105 tokenów
    assert policz_tokeny_obrazu_openai(2480, 3508, detail="high") == 1105
    assert policz_tokeny_obrazu_openai(1024, 1024, detail="high") == 85 + 4 * 170


def test_faktura_vision_przepuszcza_poprawne_sumy_i_blokuje_blad_ocr() -> None:
    poprawny_json = """
    {
      "numer_faktury": "FV/2026/04/112",
      "pozycje": [
        {
          "nazwa": "Licencja chmurowa",
          "netto": "1000.00",
          "stawka_vat_procent": 23,
          "brutto": "1230.00"
        },
        {
          "nazwa": "Wsparcie SLA",
          "netto": "500.00",
          "stawka_vat_procent": 23,
          "brutto": "615.00"
        }
      ],
      "suma_netto": "1500.00",
      "suma_vat": "345.00",
      "suma_brutto": "1845.00"
    }
    """
    faktura = FakturaVision.model_validate_json(poprawny_json)
    assert faktura.numer_faktury == "FV/2026/04/112"

    # Błąd OCR: model przeczytał '1895.00' zamiast '1845.00' (50 zł różnicy!) -> MUSI rzucić błąd!
    bledny_json = poprawny_json.replace("1845.00", "1895.00")
    with pytest.raises(ValidationError, match="suma_brutto"):
        FakturaVision.model_validate_json(bledny_json)
