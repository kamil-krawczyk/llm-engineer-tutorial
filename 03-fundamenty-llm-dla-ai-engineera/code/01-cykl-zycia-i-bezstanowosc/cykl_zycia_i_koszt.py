# plik: 01-cykl-zycia-i-bezstanowosc/cykl_zycia_i_koszt.py
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, Field

Rola = Literal["system", "user", "assistant", "tool"]


class Wiadomosc(BaseModel):
    """Pojedyncza wiadomość w historii rozmowy wysyłanej do API LLM."""

    rola: Rola
    tresc: str


@dataclass(frozen=True, slots=True)
class RaportKosztuRozmowy:
    """Łączny koszt i zużycie tokenów dla N-turowej rozmowy bezstanowej."""

    liczba_tur: int
    tokeny_wejscia_pelne: int
    tokeny_wejscia_cache: int
    tokeny_wyjscia: int
    koszt_usd: float


def symuluj_koszt_bezstanowej_rozmowy(
    liczba_tur: int,
    tokeny_system: int,
    tokeny_na_ture_user: int,
    tokeny_na_ture_assistant: int,
    cena_wejscie_za_1m: float,
    cena_wyjscie_za_1m: float,
    *,
    znizka_cache: float = 0.0,
    okno_historii_tur: int | None = None,
) -> RaportKosztuRozmowy:
    """Symuluje bezstanowe wywołania API LLM przez N tur rozmowy.

    W każdej turze aplikacja musi ponownie wysłać prompt systemowy oraz historię
    poprzednich tur (wszystkich lub ograniczonych oknem przesuwnym). Gdy włączony
    jest Prompt Caching (znizka_cache > 0), niezmienny prefiks z poprzedniej tury
    rozliczany jest po obniżonej stawce.
    """
    if liczba_tur < 1:
        raise ValueError("liczba_tur musi być >= 1")
    if tokeny_system < 0 or tokeny_na_ture_user < 0 or tokeny_na_ture_assistant < 0:
        raise ValueError("liczby tokenów nie mogą być ujemne")
    if not (0.0 <= znizka_cache < 1.0):
        raise ValueError("znizka_cache musi należeć do przedziału [0.0, 1.0)")
    if okno_historii_tur is not None and okno_historii_tur < 0:
        raise ValueError("okno_historii_tur musi być >= 0 lub None")

    tokeny_pelne = 0
    tokeny_cache = 0
    tokeny_wyjscia = 0
    tokeny_na_pare = tokeny_na_ture_user + tokeny_na_ture_assistant

    for tura in range(liczba_tur):
        poprzednie_tury = tura
        if okno_historii_tur is not None:
            poprzednie_tury = min(tura, okno_historii_tur)

        wejscie_tury = tokeny_system + poprzednie_tury * tokeny_na_pare + tokeny_na_ture_user

        # Prefiks z poprzedniej tury trafia w cache tylko wtedy, gdy historia nie została
        # ucięta z przodu przez okno przesuwne; przy oknie przesuwnym w cache zostaje
        # wyłącznie stały prompt systemowy.
        if znizka_cache > 0.0 and tura > 0:
            if okno_historii_tur is None or tura <= okno_historii_tur:
                w_cache = tokeny_system + (poprzednie_tury - 1) * tokeny_na_pare
                w_cache += tokeny_na_ture_user
            else:
                w_cache = tokeny_system
            w_cache = min(w_cache, wejscie_tury)
            tokeny_cache += w_cache
            tokeny_pelne += wejscie_tury - w_cache
        else:
            tokeny_pelne += wejscie_tury

        tokeny_wyjscia += tokeny_na_ture_assistant

    cena_cache_za_1m = cena_wejscie_za_1m * (1.0 - znizka_cache)
    koszt = (
        (tokeny_pelne / 1_000_000) * cena_wejscie_za_1m
        + (tokeny_cache / 1_000_000) * cena_cache_za_1m
        + (tokeny_wyjscia / 1_000_000) * cena_wyjscie_za_1m
    )
    return RaportKosztuRozmowy(
        liczba_tur=liczba_tur,
        tokeny_wejscia_pelne=tokeny_pelne,
        tokeny_wejscia_cache=tokeny_cache,
        tokeny_wyjscia=tokeny_wyjscia,
        koszt_usd=koszt,
    )


def renderuj_szablon_czatu(
    wiadomosci: list[Wiadomosc],
    *,
    neutralizuj_znaczniki: bool = True,
) -> str:
    """Serializuje listę wiadomości do płaskiego strumienia w konwencji ChatML.

    Pokazuje, że pod spodem model nie widzi oddzielnych struktur danych — widzi jeden
    ciąg znaków z tokenami sterującymi <|im_start|> i <|im_end|>. Bez neutralizacji
    treść użytkownika może wstrzyknąć własne znaczniki roli.
    """
    fragmenty: list[str] = []
    for msg in wiadomosci:
        tresc = msg.tresc
        if neutralizuj_znaczniki:
            tresc = tresc.replace("<|im_start|>", "[im_start]").replace("<|im_end|>", "[im_end]")
        fragmenty.append(f"<|im_start|>{msg.rola}\n{tresc}<|im_end|>\n")
    fragmenty.append("<|im_start|>assistant\n")
    return "".join(fragmenty)


class ProfilModelu(BaseModel):
    """Parametry architektury modelu istotne z punktu widzenia AI Engineera."""

    nazwa: str
    parametry_calkowite_b: float = Field(gt=0)
    parametry_aktywne_b: float = Field(gt=0)
    bajty_na_parametr: float = Field(default=2.0, gt=0)

    @property
    def czy_moe(self) -> bool:
        return self.parametry_aktywne_b < self.parametry_calkowite_b

    @property
    def pamiec_wag_gib(self) -> float:
        """Przybliżony rozmiar samych wag w GiB (1 B parametrów = 10^9 wag)."""
        bajty = self.parametry_calkowite_b * 1_000_000_000 * self.bajty_na_parametr
        return bajty / (1024**3)

    @property
    def odczyt_na_token_gib(self) -> float:
        """Ilość wag odczytywanych z pamięci VRAM przy generowaniu jednego tokenu."""
        bajty = self.parametry_aktywne_b * 1_000_000_000 * self.bajty_na_parametr
        return bajty / (1024**3)


def main() -> None:
    print("=== 1. Koszt 20-turowej bezstanowej rozmowy (3 USD / 1M in, 15 USD / 1M out) ===")
    bez_cache = symuluj_koszt_bezstanowej_rozmowy(
        liczba_tur=20,
        tokeny_system=2000,
        tokeny_na_ture_user=150,
        tokeny_na_ture_assistant=350,
        cena_wejscie_za_1m=3.0,
        cena_wyjscie_za_1m=15.0,
    )
    z_cache = symuluj_koszt_bezstanowej_rozmowy(
        liczba_tur=20,
        tokeny_system=2000,
        tokeny_na_ture_user=150,
        tokeny_na_ture_assistant=350,
        cena_wejscie_za_1m=3.0,
        cena_wyjscie_za_1m=15.0,
        znizka_cache=0.90,
    )
    z_oknem = symuluj_koszt_bezstanowej_rozmowy(
        liczba_tur=20,
        tokeny_system=2000,
        tokeny_na_ture_user=150,
        tokeny_na_ture_assistant=350,
        cena_wejscie_za_1m=3.0,
        cena_wyjscie_za_1m=15.0,
        znizka_cache=0.90,
        okno_historii_tur=4,
    )
    for etykieta, raport in [
        ("Pełna historia (bez cache)", bez_cache),
        ("Pełna historia (cache 90%)", z_cache),
        ("Okno 4 tur + cache 90%    ", z_oknem),
    ]:
        suma_in = raport.tokeny_wejscia_pelne + raport.tokeny_wejscia_cache
        print(
            f"  {etykieta} | wejście={suma_in:>7} tok "
            f"(cache={raport.tokeny_wejscia_cache:>6}) | koszt=${raport.koszt_usd:.4f}"
        )

    print("\n=== 2. Dense vs MoE (FP16 = 2 B/parametr) ===")
    modele = [
        ProfilModelu(nazwa="Dense 8B", parametry_calkowite_b=8.0, parametry_aktywne_b=8.0),
        ProfilModelu(nazwa="MoE 30B-A3B", parametry_calkowite_b=30.0, parametry_aktywne_b=3.0),
        ProfilModelu(nazwa="Dense 70B", parametry_calkowite_b=70.0, parametry_aktywne_b=70.0),
    ]
    for m in modele:
        typ = "MoE" if m.czy_moe else "Dense"
        print(
            f"  {m.nazwa:<12} ({typ:<5}) | VRAM wag={m.pamiec_wag_gib:6.2f} GiB | "
            f"odczyt/token={m.odczyt_na_token_gib:5.2f} GiB"
        )


if __name__ == "__main__":
    main()
