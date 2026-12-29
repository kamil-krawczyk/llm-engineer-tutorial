# plik: 02-generatory-typy/test_strumien_i_protokoly.py
"""Testy generatorów, dekoratorów, strukturalnych protokołów i zużycia pamięci."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from strumien_i_protokoly import (
    WynikLLM,
    porownaj_pamiec_generator_vs_lista,
    wykonaj_z_klientem,
    zmierz_czas,
)


class LokalnyStubKlienta:
    """Nie dziedziczy po KlientModelu, ale spełnia jego Protocol strukturalnie."""

    def generuj(self, prompt: str) -> WynikLLM[str]:
        return WynikLLM(
            model="stub-v1",
            status="cached",
            dane=f"odpowiedź na: {prompt}",
            tokeny=42,
        )


def test_protocol_structural_subtyping() -> None:
    klient = LokalnyStubKlienta()
    assert wykonaj_z_klientem(klient, "ping") == "[cached:stub-v1] odpowiedź na: ping"


def test_dataclass_frozen_i_slots_chronia_przed_mutacja() -> None:
    wynik = WynikLLM(model="gpt-mini", status="ok", dane="ok", tokeny=10)
    assert not hasattr(wynik, "__dict__")
    with pytest.raises(FrozenInstanceError):
        wynik.tokeny = 99  # type: ignore[misc]


def test_dekorator_zachowuje_metadane_i_rejestruje_czas() -> None:
    czasy: list[float] = []

    @zmierz_czas(czasy)
    def policz_sume(a: int, b: int) -> int:
        """Dokumentacja testowa."""
        return a + b

    assert policz_sume(2, 3) == 5
    assert policz_sume.__name__ == "policz_sume"
    assert policz_sume.__doc__ == "Dokumentacja testowa."
    assert len(czasy) == 1
    assert czasy[0] >= 0.0


def test_generator_zuzywa_rzedy_wielkosci_mniej_ram_niz_lista(tmp_path: Path) -> None:
    szczyt_gen, szczyt_list = porownaj_pamiec_generator_vs_lista(5_000, tmp_path / "test.jsonl")
    assert szczyt_list > szczyt_gen * 20
