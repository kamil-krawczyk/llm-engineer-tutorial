# plik: 02-pydanticai-agent/agent_pydanticai.py
"""Agent wsparcia B2B w PydanticAI z DI (RunContext), RBAC i typowanym wyjściem."""

from __future__ import annotations

from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict, Field
from pydantic_ai import Agent, RunContext
from pydantic_ai.models.test import TestModel


@dataclass(frozen=True, slots=True)
class ZaleznosciAgenta:
    """Kontekst wstrzykiwany do każdego narzędzia (tożsamość JWT + magazyn zgłoszeń)."""

    user_id: str
    role: frozenset[str]
    baza_zgloszen: dict[str, dict[str, str]]


class RaportZgloszenia(BaseModel):
    """Ścisły kontrakt wyjściowy agenta walidowany przez Pydantic v2."""

    model_config = ConfigDict(extra="forbid")

    id_zgloszenia: str = Field(min_length=3)
    status: str
    podsumowanie: str
    dozwolony_dostep: bool


def utworz_agenta_wsparcia(
    model: str | TestModel = "test",
) -> Agent[ZaleznosciAgenta, RaportZgloszenia]:
    """Buduje w pełni typowanego agenta PydanticAI z kontrolą uprawnień RBAC w narzędziach."""
    agent: Agent[ZaleznosciAgenta, RaportZgloszenia] = Agent(
        model=model,
        deps_type=ZaleznosciAgenta,
        output_type=RaportZgloszenia,
        instructions=(
            "Jesteś asystentem obsługi zgłoszeń B2B. Zawsze sprawdzaj status zgłoszenia "
            "narzędziem `pobierz_zgloszenie` przed wydaniem raportu."
        ),
    )

    @agent.tool
    def pobierz_zgloszenie(ctx: RunContext[ZaleznosciAgenta], id_zgloszenia: str) -> str:
        """Pobiera szczegóły zgłoszenia z wymuszeniem kontroli dostępu RBAC z `RunContext`."""
        rekord = ctx.deps.baza_zgloszen.get(id_zgloszenia)
        if rekord is None:
            return f"BRAK_DANYCH: Nie znaleziono zgłoszenia {id_zgloszenia}."

        wymagana_rola = rekord["wymagana_rola"]
        if wymagana_rola not in ctx.deps.role:
            return (
                f"BRAK_UPRAWNIEN: Użytkownik {ctx.deps.user_id} nie ma roli '{wymagana_rola}' "
                f"wymaganej dla {id_zgloszenia}."
            )
        return f"STATUS={rekord['status']} | OPIS={rekord['opis']}"

    return agent
