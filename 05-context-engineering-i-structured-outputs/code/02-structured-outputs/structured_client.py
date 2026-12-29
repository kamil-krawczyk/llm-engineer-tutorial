# plik: 02-structured-outputs/structured_client.py
"""Niezawodne Structured Outputs (Pydantic v2 + OpenAI SDK) oraz budżety Reasoning Models."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import httpx2
import openai
from openai.types.chat import ChatCompletionSystemMessageParam, ChatCompletionUserMessageParam
from openai.types.shared_params import ResponseFormatJSONSchema
from pydantic import BaseModel, ConfigDict, Field, ValidationError


class BladOdmowyModelu(RuntimeError):
    """Model odmówił wygenerowania struktury (pole `refusal` z polityki bezpieczeństwa)."""


class BladUcieciaOdpowiedzi(RuntimeError):
    """Odpowiedź została ucięta przed zamknięciem JSON-a (`finish_reason == 'length'`)."""


class OcenaZgloszenia(BaseModel):
    """Schemat Structured Output zaprojektowany pod generację autoregresyjną.

    Kluczowa zasada: pole `uzasadnienie` stoi PRZED polem `kategoria` i `priorytet`,
    dzięki czemu model najpierw analizuje fakty, a dopiero potem generuje etykietę.
    """

    model_config = ConfigDict(extra="forbid")

    uzasadnienie: str = Field(
        min_length=10,
        description="Krótka analiza faktów ze zgłoszenia (1-2 zdania) poprzedzająca decyzję.",
    )
    kategoria: Literal["awaria_produkcyjna", "platnosci", "pytanie_ogolne", "nieznane"]
    priorytet: Literal["P0", "P1", "P2", "P3"]
    numer_faktury: str | None = Field(
        default=None,
        description="Wyłącznie jawnie podany numer faktury; null jeśli brak w tekście.",
    )
    wymaga_eskalacji_czlowieka: bool


@dataclass(frozen=True, slots=True)
class KonfiguracjaRozumowania:
    """Ujednolicona mapa parametrów budżetu myślenia dla 3 dostawców Frontier."""

    dostawca: Literal["openai", "anthropic", "google"]
    poziom: Literal["brak", "niski", "sredni", "wysoki"]

    def parametry_dostawcy(self) -> dict[str, object]:
        if self.dostawca == "openai":
            mapa = {"brak": None, "niski": "low", "sredni": "medium", "wysoki": "high"}
            effort = mapa[self.poziom]
            return {} if effort is None else {"reasoning_effort": effort}
        if self.dostawca == "anthropic":
            budzety = {"brak": 0, "niski": 1024, "sredni": 4096, "wysoki": 12_000}
            tok = budzety[self.poziom]
            return (
                {"thinking": {"type": "disabled"}}
                if tok == 0
                else {"thinking": {"type": "enabled", "budget_tokens": tok}}
            )
        budzety_g = {"brak": 0, "niski": 1024, "sredni": 4096, "wysoki": 16_384}
        return {"thinking_config": {"thinking_budget": budzety_g[self.poziom]}}


def zbuduj_response_format_openai(model_cls: type[BaseModel]) -> ResponseFormatJSONSchema:
    """Tworzy obiekt `response_format` typu `json_schema` w trybie `strict: True`."""
    schemat = model_cls.model_json_schema()
    schemat["additionalProperties"] = False
    return {
        "type": "json_schema",
        "json_schema": {
            "name": model_cls.__name__,
            "strict": True,
            "schema": schemat,
        },
    }


async def klasyfikuj_zgloszenie_openai(
    tresc_zgloszenia: str,
    *,
    api_key: str,
    model: str = "gpt-4.1",
    max_tokens: int = 400,
    http_client: httpx2.AsyncClient | None = None,
) -> OcenaZgloszenia:
    """Wywołuje OpenAI ze ścisłym JSON Schema i jawnie obsługuje `refusal` oraz `length`."""
    klient = openai.AsyncOpenAI(api_key=api_key, max_retries=0, http_client=http_client)
    odp = await klient.chat.completions.create(
        model=model,
        temperature=0.0,
        max_tokens=max_tokens,
        response_format=zbuduj_response_format_openai(OcenaZgloszenia),
        messages=[
            ChatCompletionSystemMessageParam(
                role="system",
                content=(
                    "Klasyfikuj zgłoszenia B2B wyłącznie na podstawie podanej treści. "
                    "Nigdy nie zgaduj numeru faktury — zwróć null, jeśli go nie ma."
                ),
            ),
            ChatCompletionUserMessageParam(role="user", content=tresc_zgloszenia),
        ],
    )

    wybor = odp.choices[0]
    if wybor.message.refusal:
        raise BladOdmowyModelu(f"Model odmówił odpowiedzi: {wybor.message.refusal}")
    if wybor.finish_reason == "length":
        raise BladUcieciaOdpowiedzi(
            f"Odpowiedź została ucięta przy limicie max_tokens={max_tokens} przed domknięciem JSON."
        )

    surowy = wybor.message.content
    if not surowy:
        raise ValueError("Model zwrócił pustą treść odpowiedzi.")

    try:
        return OcenaZgloszenia.model_validate_json(surowy)
    except ValidationError as err:
        raise ValueError(f"Odpowiedź nie spełnia schematu OcenaZgloszenia: {err}") from err
