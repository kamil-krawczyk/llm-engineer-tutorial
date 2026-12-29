# plik: 02-tool-use-i-hitl/petla_agenta.py
"""Ręczna pętla agenta Tool Use z walidacją Pydantic, idempotentnością, budżetem i HITL."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, ValidationError


class ArgumentyZwrotu(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id_zamowienia: str = Field(pattern=r"^ORD-\d{4}$")
    kwota_pln: float = Field(gt=0.0, le=5000.0)
    klucz_idempotentnosci: str = Field(min_length=4, max_length=64)


class ArgumentyStatusu(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id_zamowienia: str = Field(pattern=r"^ORD-\d{4}$")


@dataclass(frozen=True, slots=True)
class WywolanieNarzedzia:
    nazwa: str
    argumenty: dict[str, object]


@dataclass(frozen=True, slots=True)
class KrokModelu:
    """Wynik pojedynczej iteracji modelu: albo prośba o narzędzie, albo finalna odpowiedź."""

    koszt_usd: float
    wywolanie_narzedzia: WywolanieNarzedzia | None = None
    odpowiedz_koncowa: str | None = None


class SilnikDecyzyjnyAgenta(Protocol):
    def nastepny_krok(self, historia: list[dict[str, str]]) -> KrokModelu: ...


@dataclass(frozen=True, slots=True)
class DefinicjaNarzedzia:
    nazwa: str
    opis: str
    schemat: type[BaseModel]
    funkcja: Callable[[BaseModel], str]
    wymaga_zatwierdzenia: bool = False


@dataclass(slots=True)
class StanAgenta:
    status: Literal["completed", "waiting_approval", "budget_exceeded", "max_steps_exceeded"]
    odpowiedz: str | None = None
    oczekujaca_akcja: WywolanieNarzedzia | None = None
    kroki_wykonane: int = 0
    laczny_koszt_usd: float = 0.0
    historia: list[dict[str, str]] = field(default_factory=list)


class WykonawcaAgenta:
    """Deterministyczna pętla Tool Use z walidacją, idempotentnością, limitami i pauzą HITL."""

    def __init__(
        self,
        narzedzia: list[DefinicjaNarzedzia],
        *,
        max_krokow: int = 5,
        max_koszt_usd: float = 0.25,
    ) -> None:
        self._narzedzia = {n.nazwa: n for n in narzedzia}
        self._max_krokow = max_krokow
        self._max_koszt_usd = max_koszt_usd
        self._wykonane_klucze_idempotentnosci: dict[str, str] = {}

    def _wykonaj_narzedzie(self, wywolanie: WywolanieNarzedzia) -> tuple[bool, str]:
        """Zwraca (czy_sukces, wynik_lub_blad_naprawczy_dla_modelu)."""
        defn = self._narzedzia.get(wywolanie.nazwa)
        if defn is None:
            dostepne = sorted(self._narzedzia)
            return False, f"Nieznane narzędzie '{wywolanie.nazwa}'. Dostępne: {dostepne}"

        try:
            zwalidowane = defn.schemat.model_validate(wywolanie.argumenty)
        except ValidationError as err:
            return False, f"Błąd walidacji argumentów narzędzia '{wywolanie.nazwa}': {err}"

        # Ochrona idempotentności: ten sam klucz nigdy nie wykonuje przelewu/zwrotu dwa razy!
        klucz = getattr(zwalidowane, "klucz_idempotentnosci", None)
        if isinstance(klucz, str) and klucz in self._wykonane_klucze_idempotentnosci:
            poprzedni = self._wykonane_klucze_idempotentnosci[klucz]
            return True, f"[IDEMPOTENT_REPLAY] {poprzedni}"

        wynik = defn.funkcja(zwalidowane)
        if isinstance(klucz, str):
            self._wykonane_klucze_idempotentnosci[klucz] = wynik
        return True, wynik

    def uruchom(
        self,
        zadanie: str,
        silnik: SilnikDecyzyjnyAgenta,
        *,
        stan_poczatkowy: StanAgenta | None = None,
        zatwierdzono_oczekujaca: bool = False,
    ) -> StanAgenta:
        """Uruchamia lub wznawia pętlę agenta po decyzji Human-in-the-Loop."""
        stan = stan_poczatkowy or StanAgenta(
            status="completed",
            historia=[{"role": "user", "content": zadanie}],
        )

        # Wznowienie po pauzie HITL: wykonaj zatwierdzoną akcję przed kolejnym krokiem modelu
        if stan.status == "waiting_approval" and stan.oczekujaca_akcja is not None:
            if not zatwierdzono_oczekujaca:
                stan.historia.append(
                    {
                        "role": "tool",
                        "content": "OPERATOR_ODRZUCIL: Akcja zablokowana przez człowieka.",
                    }
                )
                stan.oczekujaca_akcja = None
            else:
                _, wynik = self._wykonaj_narzedzie(stan.oczekujaca_akcja)
                stan.historia.append({"role": "tool", "content": wynik})
                stan.oczekujaca_akcja = None

        while stan.kroki_wykonane < self._max_krokow:
            krok = silnik.nastepny_krok(stan.historia)
            stan.kroki_wykonane += 1
            stan.laczny_koszt_usd = round(stan.laczny_koszt_usd + krok.koszt_usd, 6)

            if stan.laczny_koszt_usd > self._max_koszt_usd:
                stan.status = "budget_exceeded"
                return stan

            if krok.wywolanie_narzedzia is None:
                stan.status = "completed"
                stan.odpowiedz = krok.odpowiedz_koncowa or ""
                return stan

            wyw = krok.wywolanie_narzedzia
            defn = self._narzedzia.get(wyw.nazwa)
            if defn is not None and defn.wymaga_zatwierdzenia:
                # Waliduj argumenty zanim w ogóle przerwiesz pracę człowiekowi!
                try:
                    defn.schemat.model_validate(wyw.argumenty)
                except ValidationError as err:
                    stan.historia.append({"role": "tool", "content": f"Błąd argumentów: {err}"})
                    continue
                stan.status = "waiting_approval"
                stan.oczekujaca_akcja = wyw
                return stan

            _, wynik_narzedzia = self._wykonaj_narzedzie(wyw)
            stan.historia.append({"role": "tool", "content": wynik_narzedzia})

        stan.status = "max_steps_exceeded"
        return stan
