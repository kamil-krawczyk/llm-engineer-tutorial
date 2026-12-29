# plik: 02-tool-use-i-hitl/test_petla_agenta.py
"""Testy pętli agenta: samonaprawa błędnych argumentów, HITL, idempotentność i limity."""

from __future__ import annotations

from pydantic import BaseModel

from petla_agenta import (
    ArgumentyStatusu,
    ArgumentyZwrotu,
    DefinicjaNarzedzia,
    KrokModelu,
    WykonawcaAgenta,
    WywolanieNarzedzia,
)


class SkryptowySilnik:
    """Deterministyczny zamiennik modelu zwracający kolejno zaplanowane kroki."""

    def __init__(self, kroki: list[KrokModelu]) -> None:
        self._kroki = list(kroki)

    def nastepny_krok(self, historia: list[dict[str, str]]) -> KrokModelu:
        return self._kroki.pop(0)


def test_agent_naprawia_bledny_argument_pauzuje_hitl_i_chroni_idempotentnosc() -> None:
    wykonane_zwroty: list[str] = []

    def sprawdz_status(arg: BaseModel) -> str:
        assert isinstance(arg, ArgumentyStatusu)
        return f"Zamówienie {arg.id_zamowienia}: opłacone 250 PLN"

    def wykonaj_zwrot(arg: BaseModel) -> str:
        assert isinstance(arg, ArgumentyZwrotu)
        wykonane_zwroty.append(arg.id_zamowienia)
        return f"Zwrócono {arg.kwota_pln} PLN dla {arg.id_zamowienia}"

    wykonawca = WykonawcaAgenta(
        narzedzia=[
            DefinicjaNarzedzia("status", "Sprawdza status", ArgumentyStatusu, sprawdz_status),
            DefinicjaNarzedzia(
                "zwrot",
                "Wykonuje zwrot pieniędzy",
                ArgumentyZwrotu,
                wykonaj_zwrot,
                wymaga_zatwierdzenia=True,
            ),
        ],
        max_krokow=6,
        max_koszt_usd=0.50,
    )

    silnik = SkryptowySilnik(
        [
            # Krok 1: model podaje zły format ID -> pętla NIE pada, oddaje błąd naprawczy!
            KrokModelu(0.01, WywolanieNarzedzia("status", {"id_zamowienia": "ZLE-ID"})),
            # Krok 2: model poprawia ID -> sukces
            KrokModelu(0.01, WywolanieNarzedzia("status", {"id_zamowienia": "ORD-1024"})),
            # Krok 3: model prosi o destrukcyjny zwrot -> PAUZA HITL!
            KrokModelu(
                0.02,
                WywolanieNarzedzia(
                    "zwrot",
                    {
                        "id_zamowienia": "ORD-1024",
                        "kwota_pln": 250.0,
                        "klucz_idempotentnosci": "ref-ord-1024",
                    },
                ),
            ),
            # Krok 4 (po wznowieniu): ponowne wywołanie tego samego klucza -> IDEMPOTENT_REPLAY
            KrokModelu(
                0.02,
                WywolanieNarzedzia(
                    "zwrot",
                    {
                        "id_zamowienia": "ORD-1024",
                        "kwota_pln": 250.0,
                        "klucz_idempotentnosci": "ref-ord-1024",
                    },
                ),
            ),
            KrokModelu(0.01, odpowiedz_koncowa="Zwrot dla ORD-1024 został zrealizowany."),
        ]
    )

    stan_pauza = wykonawca.uruchom("Zwróć pieniądze za ORD-1024", silnik)
    assert stan_pauza.status == "waiting_approval"
    assert stan_pauza.oczekujaca_akcja is not None
    assert stan_pauza.oczekujaca_akcja.nazwa == "zwrot"
    # Pieniądze NIE mogły zostać wysłane przed zatwierdzeniem człowieka!
    assert wykonane_zwroty == []

    # Operator zatwierdza pierwszą akcję -> agent robi krok 4 (powtórka klucza), pauzuje ponownie
    stan_pauza2 = wykonawca.uruchom(
        "Zwróć pieniądze za ORD-1024",
        silnik,
        stan_poczatkowy=stan_pauza,
        zatwierdzono_oczekujaca=True,
    )
    assert stan_pauza2.status == "waiting_approval"
    assert wykonane_zwroty == ["ORD-1024"]

    # Nawet przy ponownym zatwierdzeniu duplikatu ten sam klucz NIE robi drugiego przelewu!
    stan_koniec = wykonawca.uruchom(
        "Zwróć pieniądze za ORD-1024",
        silnik,
        stan_poczatkowy=stan_pauza2,
        zatwierdzono_oczekujaca=True,
    )
    assert stan_koniec.status == "completed"
    assert wykonane_zwroty == ["ORD-1024"]
    assert any("IDEMPOTENT_REPLAY" in h["content"] for h in stan_koniec.historia)


def test_bezpiecznik_budzetu_i_limit_krokow_zatrzymuja_petle() -> None:
    def status(_: BaseModel) -> str:
        return "ok"

    wykonawca_budzet = WykonawcaAgenta(
        [DefinicjaNarzedzia("status", "status", ArgumentyStatusu, status)],
        max_krokow=10,
        max_koszt_usd=0.05,
    )
    drogie_kroki = [
        KrokModelu(0.03, WywolanieNarzedzia("status", {"id_zamowienia": "ORD-0001"}))
        for _ in range(5)
    ]
    stan_b = wykonawca_budzet.uruchom("test", SkryptowySilnik(drogie_kroki))
    assert stan_b.status == "budget_exceeded"
    assert stan_b.kroki_wykonane == 2

    wykonawca_kroki = WykonawcaAgenta(
        [DefinicjaNarzedzia("status", "status", ArgumentyStatusu, status)],
        max_krokow=3,
        max_koszt_usd=10.0,
    )
    tanie_kroki = [
        KrokModelu(0.001, WywolanieNarzedzia("status", {"id_zamowienia": "ORD-0001"}))
        for _ in range(10)
    ]
    stan_k = wykonawca_kroki.uruchom("test", SkryptowySilnik(tanie_kroki))
    assert stan_k.status == "max_steps_exceeded"
    assert stan_k.kroki_wykonane == 3
