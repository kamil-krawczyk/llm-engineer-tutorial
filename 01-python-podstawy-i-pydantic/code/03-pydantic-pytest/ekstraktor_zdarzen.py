# plik: 03-pydantic-pytest/ekstraktor_zdarzen.py
"""Typowany parser konfiguracji modeli i ekstraktor zdarzeń JSONL oparty na Pydantic v2."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, field_validator, model_validator


class KonfiguracjaModelu(BaseModel):
    """Ścisły kontrakt konfiguracji modelu LLM wczytywany z JSON/YAML."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    dostawca: Literal["openai", "anthropic", "google"]
    nazwa_modelu: str = Field(min_length=2, max_length=80)
    temperatura: float = Field(default=0.0, ge=0.0, le=2.0)
    max_tokenow_wyjscia: int = Field(default=1024, ge=1, le=64_000)
    limit_kosztu_usd: float = Field(default=0.50, gt=0.0, le=50.0)
    tryb_rozumowania: bool = False

    @field_validator("nazwa_modelu")
    @classmethod
    def usun_biale_znaki(cls, wartosc: str) -> str:
        oczyszczona = wartosc.strip()
        if " " in oczyszczona:
            raise ValueError("Identyfikator modelu nie może zawierać spacji.")
        return oczyszczona

    @model_validator(mode="after")
    def sprawdz_regule_rozumowania(self) -> Self:
        if self.tryb_rozumowania and self.temperatura != 0.0:
            raise ValueError(
                "W trybie rozumowania wymagana jest deterministyczna temperatura 0.0."
            )
        return self


class ZdarzenieToken(BaseModel):
    """Zdarzenie strumienia SSE: kolejny fragment tekstu."""

    typ: Literal["token"] = "token"
    tekst: str = Field(min_length=1)


class ZdarzenieWywolanieNarzedzia(BaseModel):
    """Zdarzenie strumienia SSE: model prosi o wywołanie narzędzia."""

    typ: Literal["tool_call"] = "tool_call"
    nazwa_narzedzia: str = Field(pattern=r"^[a-z][a-z0-9_]{1,40}$")
    argumenty: dict[str, object]


class ZdarzenieKoniec(BaseModel):
    """Zdarzenie strumienia SSE: zakończenie generacji ze statystyką tokenów."""

    typ: Literal["done"] = "done"
    tokeny_wejsciowe: int = Field(ge=0)
    tokeny_wyjsciowe: int = Field(ge=0)


ZdarzenieStrumienia = Annotated[
    ZdarzenieToken | ZdarzenieWywolanieNarzedzia | ZdarzenieKoniec,
    Field(discriminator="typ"),
]

ADAPTER_ZDARZEN: TypeAdapter[ZdarzenieStrumienia] = TypeAdapter(ZdarzenieStrumienia)

_FENCE_JSON_RE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL)


def wyciagnij_json_z_odpowiedzi_llm(surowy_tekst: str) -> str:
    """Usuwa opcjonalne ogrodzenie markdown (```json ... ```), jeśli model je dopisał."""
    dopasowanie = _FENCE_JSON_RE.search(surowy_tekst)
    if dopasowanie:
        return dopasowanie.group(1).strip()
    return surowy_tekst.strip()


def parsuj_zdarzenie_llm(surowy_tekst: str) -> ZdarzenieStrumienia:
    """Waliduje surową odpowiedź tekstową modelu bezpośrednio przez rdzeń pydantic-core."""
    czysty_json = wyciagnij_json_z_odpowiedzi_llm(surowy_tekst)
    return ADAPTER_ZDARZEN.validate_json(czysty_json)


def wczytaj_zdarzenia_jsonl(sciezka: Path) -> tuple[list[ZdarzenieStrumienia], list[str]]:
    """Przetwarza plik JSONL, rozdzielając poprawne zdarzenia od błędnych linii (dead-letter)."""
    poprawne: list[ZdarzenieStrumienia] = []
    bledy: list[str] = []

    with sciezka.open("r", encoding="utf-8") as plik:
        for nr_linii, linia in enumerate(plik, start=1):
            oczyszczona = linia.strip()
            if not oczyszczona:
                continue
            try:
                poprawne.append(ADAPTER_ZDARZEN.validate_json(oczyszczona))
            except Exception as err:
                bledy.append(f"Linia {nr_linii}: {err}")
    return poprawne, bledy


def pokaz_schemat_json() -> str:
    """Eksportuje JSON Schema dla dyskryminowanej unii (gotowy pod Structured Outputs)."""
    return json.dumps(ADAPTER_ZDARZEN.json_schema(), ensure_ascii=False, indent=2)


if __name__ == "__main__":
    print(pokaz_schemat_json())
