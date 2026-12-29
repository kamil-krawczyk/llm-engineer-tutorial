# plik: 02-multi-agent-a2a/test_multi_agent_a2a.py
"""Testy równoległego orkiestratora subagentów, budżetu kosztów, trace_id i A2A Agent Card."""

from __future__ import annotations

import asyncio

import pytest
from pydantic import ValidationError

from multi_agent_a2a import (
    AgentCardA2A,
    BladBudzetuRoju,
    OrkiestratorSubagentow,
    WynikSubagenta,
    ZadanieSubagenta,
)


class StubSubagent:
    def __init__(self, nazwa: str, podsumowanie: str, koszt_usd: float, tokeny_wew: int) -> None:
        self.nazwa = nazwa
        self._podsumowanie = podsumowanie
        self._koszt = koszt_usd
        self._tokeny_wew = tokeny_wew

    async def wykonaj(self, zadanie: ZadanieSubagenta) -> WynikSubagenta:
        await asyncio.sleep(0.01)
        return WynikSubagenta(
            agent=self.nazwa,
            trace_id=zadanie.trace_id,
            podsumowanie=self._podsumowanie,
            koszt_usd=self._koszt,
            zuzyte_tokeny_wewnetrzne=self._tokeny_wew,
        )


async def test_orkiestrator_propaguje_trace_id_i_izoluje_kontekst_subagentow() -> None:
    subagenci = [
        StubSubagent("research_rag", "SLA P0 = 15 min.", 0.04, tokeny_wew=8_000),
        StubSubagent("sql_analityk", "3 incydenty P0 w Q3.", 0.03, tokeny_wew=6_000),
    ]
    ork = OrkiestratorSubagentow(subagenci, max_budzet_usd=0.20)
    raport = await ork.wykonaj_rownolegle("trace-abc-123", "Raport SLA za Q3")

    assert raport.trace_id == "trace-abc-123"
    assert all(w.trace_id == "trace-abc-123" for w in raport.wyniki_subagentow)
    assert raport.laczny_koszt_usd == pytest.approx(0.07)
    assert raport.tokeny_zaoszczedzone_przez_izolacje > 13_000
    assert "[research_rag]" in raport.synteza
    assert "[sql_analityk]" in raport.synteza


async def test_orkiestrator_blokuje_przekroczenie_budzetu() -> None:
    subagenci = [
        StubSubagent("a1", "OK", 0.30, tokeny_wew=2_000),
        StubSubagent("a2", "OK", 0.30, tokeny_wew=2_000),
    ]
    ork = OrkiestratorSubagentow(subagenci, max_budzet_usd=0.50)
    with pytest.raises(BladBudzetuRoju, match="Przekroczono budżet"):
        await ork.wykonaj_rownolegle("trace-over", "Zbyt drogie zadanie")


def test_agent_card_a2a_waliduje_kontrakt_odkrywania() -> None:
    karta = AgentCardA2A(
        name="billing-compliance-agent",
        url="https://agents.firma.pl/billing",
        version="1.2.0",
        skills=["audit_invoice", "verify_vat"],
    )
    assert karta.auth_schemes == ["oauth2"]

    with pytest.raises(ValidationError):
        AgentCardA2A(
            name="x",
            url="ftp://niepoprawny",
            version="v1",
            skills=[],
        )
