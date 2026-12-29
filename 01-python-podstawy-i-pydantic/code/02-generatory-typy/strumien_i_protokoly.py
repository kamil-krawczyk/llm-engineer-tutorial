# plik: 02-generatory-typy/strumien_i_protokoly.py
"""Generatory (yield), dekoratory, Protocol (structural subtyping) i dataclass(slots=True)."""

from __future__ import annotations

import functools
import json
import time
import tracemalloc
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal, Protocol


@dataclass(frozen=True, slots=True)
class WynikLLM[T]:
    """Niemutowalny, kompaktowy kontener odpowiedzi z metadanymi zużycia."""

    model: str
    status: Literal["ok", "cached", "fallback"]
    dane: T
    tokeny: Annotated[int, "Łączna liczba tokenów zużytych w wywołaniu"]


class KlientModelu(Protocol):
    """Strukturalny kontrakt klienta LLM — odpowiednik interfejsu w Go.

    Każda klasa implementująca metodę `generuj(...)` spełnia ten protokół
    bez jawnego dziedziczenia.
    """

    def generuj(self, prompt: str) -> WynikLLM[str]: ...


def zmierz_czas[**P, R](
    rejestrowane_ms: list[float],
) -> Callable[[Callable[P, R]], Callable[P, R]]:
    """Dekorator mierzący czas wykonania funkcji z zachowaniem metadanych (`functools.wraps`)."""

    def dekorator(funkcja: Callable[P, R]) -> Callable[P, R]:
        @functools.wraps(funkcja)
        def owijka(*args: P.args, **kwargs: P.kwargs) -> R:
            start = time.perf_counter()
            try:
                return funkcja(*args, **kwargs)
            finally:
                rejestrowane_ms.append((time.perf_counter() - start) * 1000.0)

        return owijka

    return dekorator


def strumieniuj_jsonl(sciezka: Path) -> Iterator[dict[str, object]]:
    """Leniwy generator czytający duży plik JSONL linia po linii w stałej pamięci O(1)."""
    with sciezka.open("r", encoding="utf-8") as plik:
        for linia in plik:
            oczyszczona = linia.strip()
            if oczyszczona:
                obiekt = json.loads(oczyszczona)
                if isinstance(obiekt, dict):
                    yield obiekt


def wczytaj_caly_jsonl_do_listy(sciezka: Path) -> list[dict[str, object]]:
    """Zachłanne wczytanie całego pliku JSONL do listy w RAM (pamięć O(N))."""
    return list(strumieniuj_jsonl(sciezka))


def wykonaj_z_klientem(klient: KlientModelu, prompt: str) -> str:
    """Przyjmuje dowolny obiekt spełniający protokół `KlientModelu`."""
    wynik = klient.generuj(prompt)
    return f"[{wynik.status}:{wynik.model}] {wynik.dane}"


def porownaj_pamiec_generator_vs_lista(liczba_wierszy: int, tmp_plik: Path) -> tuple[int, int]:
    """Mierzy szczytowe zużycie RAM (w bajtach) przy liczeniu tokenów: generator vs lista."""
    with tmp_plik.open("w", encoding="utf-8") as f:
        for i in range(liczba_wierszy):
            rekord = {"id": i, "tokens": (i % 50) + 10, "text": "x" * 120}
            f.write(json.dumps(rekord) + "\n")

    tracemalloc.start()
    suma_gen = sum(int(str(r["tokens"])) for r in strumieniuj_jsonl(tmp_plik))
    _, szczyt_gen = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    tracemalloc.start()
    wszystkie = wczytaj_caly_jsonl_do_listy(tmp_plik)
    suma_list = sum(int(str(r["tokens"])) for r in wszystkie)
    _, szczyt_list = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    assert suma_gen == suma_list
    return szczyt_gen, szczyt_list


if __name__ == "__main__":
    import tempfile

    with tempfile.TemporaryDirectory() as katalog:
        plik = Path(katalog) / "dane.jsonl"
        gen_b, list_b = porownaj_pamiec_generator_vs_lista(20_000, plik)
        print(f"Szczyt RAM (generator, 20k wierszy): {gen_b / 1024:.1f} KiB")
        print(f"Szczyt RAM (lista,     20k wierszy): {list_b / 1024:.1f} KiB")
        print(f"Redukcja szczytowego RAM:            {list_b / max(gen_b, 1):.1f}x")
