# plik: 02-pydanticai-agent/test_agent_pydanticai.py
"""Deterministyczne testy agenta PydanticAI przez FunctionModel i TestModel (koszt $0)."""

from __future__ import annotations

import json

from pydantic_ai.messages import (
    ModelMessage,
    ModelResponse,
    ToolCallPart,
    ToolReturnPart,
)
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.models.test import TestModel

from agent_pydanticai import RaportZgloszenia, ZaleznosciAgenta, utworz_agenta_wsparcia

BAZA = {
    "INC-101": {
        "status": "otwarte",
        "opis": "Przekroczony timeout bramki płatności",
        "wymagana_rola": "support",
    },
    "INC-999": {
        "status": "poufne",
        "opis": "Audyt bezpieczeństwa płac zarządu",
        "wymagana_rola": "security_admin",
    },
}


async def test_pydanticai_function_model_weryfikuje_rbac_w_narzedziu() -> None:
    def logika_modelu(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        # Krok 1: poproś o narzędzie pobierz_zgloszenie dla INC-999
        zwroty_narzedzi = [
            part
            for msg in messages
            for part in msg.parts
            if isinstance(part, ToolReturnPart)
        ]
        if not zwroty_narzedzi:
            return ModelResponse(
                parts=[
                    ToolCallPart(
                        tool_name="pobierz_zgloszenie",
                        args={"id_zgloszenia": "INC-999"},
                    )
                ]
            )

        wynik_narzedzia = str(zwroty_narzedzi[-1].content)
        dozwolone = "BRAK_UPRAWNIEN" not in wynik_narzedzia
        final_tool_name = info.output_tools[0].name if info.output_tools else "final_result"
        return ModelResponse(
            parts=[
                ToolCallPart(
                    tool_name=final_tool_name,
                    args=json.dumps(
                        {
                            "id_zgloszenia": "INC-999",
                            "status": "odmowa" if not dozwolone else "poufne",
                            "podsumowanie": wynik_narzedzia,
                            "dozwolony_dostep": dozwolone,
                        }
                    ),
                )
            ]
        )

    agent = utworz_agenta_wsparcia()
    zaleznosci_support = ZaleznosciAgenta(
        user_id="jan_support",
        role=frozenset({"support"}),
        baza_zgloszen=BAZA,
    )
    zaleznosci_admin = ZaleznosciAgenta(
        user_id="anna_sec",
        role=frozenset({"support", "security_admin"}),
        baza_zgloszen=BAZA,
    )

    with agent.override(model=FunctionModel(logika_modelu)):
        odmowa = await agent.run("Sprawdź INC-999", deps=zaleznosci_support)
        dostep = await agent.run("Sprawdź INC-999", deps=zaleznosci_admin)

    assert isinstance(odmowa.output, RaportZgloszenia)
    assert odmowa.output.dozwolony_dostep is False
    assert "BRAK_UPRAWNIEN" in odmowa.output.podsumowanie
    assert "Audyt bezpieczeństwa" not in odmowa.output.podsumowanie

    assert dostep.output.dozwolony_dostep is True
    assert "Audyt bezpieczeństwa" in dostep.output.podsumowanie


async def test_pydanticai_test_model_waliduje_schemat_wyjscia() -> None:
    agent = utworz_agenta_wsparcia()
    deps = ZaleznosciAgenta(user_id="u1", role=frozenset({"support"}), baza_zgloszen=BAZA)
    with agent.override(
        model=TestModel(
            custom_output_args={
                "id_zgloszenia": "INC-101",
                "status": "otwarte",
                "podsumowanie": "Zgłoszenie w toku.",
                "dozwolony_dostep": True,
            }
        )
    ):
        wynik = await agent.run("Sprawdź INC-101", deps=deps)

    assert wynik.output.id_zgloszenia == "INC-101"
    assert wynik.output.dozwolony_dostep is True
