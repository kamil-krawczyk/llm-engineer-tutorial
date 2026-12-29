# plik: 03-pydantic-pytest/test_ekstraktor_zdarzen.py
"""Testy inżynierskie w pytest: fixtures, parametrize, walidacja Pydantic v2 i JSON Schema."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from ekstraktor_zdarzen import (
    KonfiguracjaModelu,
    ZdarzenieKoniec,
    ZdarzenieToken,
    ZdarzenieWywolanieNarzedzia,
    parsuj_zdarzenie_llm,
    pokaz_schemat_json,
    wczytaj_zdarzenia_jsonl,
)


@pytest.fixture
def plik_zdarzen_jsonl(tmp_path: Path) -> Path:
    sciezka = tmp_path / "strumien.jsonl"
    linie = [
        '{"typ": "token", "tekst": "Cześć"}',
        '{"typ": "tool_call", "nazwa_narzedzia": "szukaj_w_rag", "argumenty": {"k": 5}}',
        '{"typ": "token", "tekst": ""}',  # Błąd: pusty tekst (min_length=1)
        '{"typ": "nieznany", "x": 1}',  # Błąd: nieznany dyskryminator
        '{"typ": "done", "tokeny_wejsciowe": 1200, "tokeny_wyjsciowe": 85}',
    ]
    sciezka.write_text("\n".join(linie) + "\n", encoding="utf-8")
    return sciezka


@pytest.mark.parametrize(
    ("surowy", "oczekiwany_typ"),
    [
        ('{"typ": "token", "tekst": "A"}', ZdarzenieToken),
        (
            '```json\n'
            '{"typ": "tool_call", "nazwa_narzedzia": "pobierz_kurs", "argumenty": {}}\n'
            '```',
            ZdarzenieWywolanieNarzedzia,
        ),
        ('{"typ": "done", "tokeny_wejsciowe": 10, "tokeny_wyjsciowe": 2}', ZdarzenieKoniec),
    ],
)
def test_parsuj_zdarzenie_rozpoznaje_wariant_unii(
    surowy: str,
    oczekiwany_typ: type[object],
) -> None:
    zdarzenie = parsuj_zdarzenie_llm(surowy)
    assert isinstance(zdarzenie, oczekiwany_typ)


def test_konfiguracja_odrzuca_nieznane_pola_i_bledna_temperature() -> None:
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        KonfiguracjaModelu.model_validate(
            {
                "dostawca": "anthropic",
                "nazwa_modelu": "claude-sonnet-4",
                "literowka_pola": True,
            }
        )

    with pytest.raises(ValidationError, match="deterministyczna temperatura"):
        KonfiguracjaModelu(
            dostawca="openai",
            nazwa_modelu="o3-mini",
            temperatura=0.7,
            tryb_rozumowania=True,
        )


def test_wczytaj_zdarzenia_jsonl_oddziela_bledne_rekordy(plik_zdarzen_jsonl: Path) -> None:
    poprawne, bledy = wczytaj_zdarzenia_jsonl(plik_zdarzen_jsonl)
    assert len(poprawne) == 3
    assert len(bledy) == 2
    assert "Linia 3:" in bledy[0]
    assert "Linia 4:" in bledy[1]


def test_eksport_json_schema_zawiera_dyskryminator() -> None:
    schemat = json.loads(pokaz_schemat_json())
    assert schemat["discriminator"]["propertyName"] == "typ"
    assert set(schemat["discriminator"]["mapping"].keys()) == {"token", "tool_call", "done"}
