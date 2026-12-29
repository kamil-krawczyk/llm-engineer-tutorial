# plik: 01-model-pamieci/sesja_czatu.py
"""Demonstracja modelu referencji, kopiowania, context managera i łańcucha wyjątków."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from types import TracebackType
from typing import Literal, TextIO


class BladHistoriiCzatu(RuntimeError):
    """Domenowy błąd operacji na historii konwersacji LLM."""


def dodaj_wiadomosc_bezpiecznie(
    tresc: str,
    rola: str = "user",
    historia: list[dict[str, str]] | None = None,
) -> list[dict[str, str]]:
    """Zwraca nową listę z dopisaną wiadomością bez mutowania argumentu wejściowego.

    Celowo używa `historia: list[...] | None = None` zamiast mutowalnego domyślnego `[]`
    oraz głębokiej kopii słowników wiadomości, aby uniknąć wycieku kontekstu między sesjami.
    """
    bazowa = copy.deepcopy(historia) if historia is not None else []
    bazowa.append({"role": rola, "content": tresc})
    return bazowa


def filtruj_wiadomosci_uzytkownika(
    historia: list[dict[str, str]],
    min_znakow: int = 1,
) -> list[str]:
    """Wyciąga niepuste treści wiadomości użytkownika za pomocą list comprehension."""
    return [
        w["content"].strip()
        for w in historia
        if w.get("role") == "user" and len(w.get("content", "").strip()) >= min_znakow
    ]


class DziennikSesjiLLM:
    """Context manager zapisujący transkrypcję sesji do pliku JSONL.

    Odpowiednik wzorca `defer f.Close()` z Go: metoda `__exit__` wykona się zawsze,
    nawet jeśli w bloku `with` zostanie rzucony wyjątek.
    """

    def __init__(self, sciezka: Path) -> None:
        self.sciezka = sciezka
        self._plik: TextIO | None = None
        self.zamkniety: bool = False
        self.liczba_zapisow: int = 0

    def __enter__(self) -> DziennikSesjiLLM:
        self.sciezka.parent.mkdir(parents=True, exist_ok=True)
        self._plik = self.sciezka.open("a", encoding="utf-8")
        self.zamkniety = False
        return self

    def zapisz(self, rekord: dict[str, object]) -> None:
        if self.zamkniety or self._plik is None:
            raise BladHistoriiCzatu("Próba zapisu do zamkniętego dziennika sesji.")
        self._plik.write(json.dumps(rekord, ensure_ascii=False) + "\n")
        self._plik.flush()
        self.liczba_zapisow += 1

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> Literal[False]:
        if self._plik is not None:
            self._plik.close()
        self.zamkniety = True
        # Zwrócenie False oznacza: NIE tłum wyjątku, pozwól mu propagować dalej.
        return False


def wczytaj_historie_jsonl(sciezka: Path) -> list[dict[str, object]]:
    """Wczytuje historię JSONL z czytelnym łańcuchem wyjątków (`raise ... from err`)."""
    if not sciezka.exists():
        raise BladHistoriiCzatu(f"Brak pliku historii: {sciezka}")

    wynik: list[dict[str, object]] = []
    with sciezka.open("r", encoding="utf-8") as plik:
        for nr_linii, linia in enumerate(plik, start=1):
            oczyszczona = linia.strip()
            if not oczyszczona:
                continue
            try:
                obiekt = json.loads(oczyszczona)
            except json.JSONDecodeError as err:
                raise BladHistoriiCzatu(
                    f"Uszkodzony JSON w pliku {sciezka.name}, linia {nr_linii}."
                ) from err
            if not isinstance(obiekt, dict):
                typ_nazwy = type(obiekt).__name__
                raise BladHistoriiCzatu(
                    f"Oczekiwano obiektu JSON w linii {nr_linii}, otrzymano {typ_nazwy}."
                )
            wynik.append(obiekt)
    return wynik
