# plik: 02-structured-outputs/test_structured_client.py
"""Testy Structured Outputs: poprawna ekstrakcja, refusal, ucięcie length i Reasoning budgets."""

from __future__ import annotations

import json

import httpx2
import pytest

from structured_client import (
    BladOdmowyModelu,
    BladUcieciaOdpowiedzi,
    KonfiguracjaRozumowania,
    OcenaZgloszenia,
    klasyfikuj_zgloszenie_openai,
)


def _odpowiedz_chat(
    *,
    content: str | None,
    finish_reason: str = "stop",
    refusal: str | None = None,
) -> httpx2.Response:
    return httpx2.Response(
        200,
        json={
            "id": "chatcmpl-struct",
            "object": "chat.completion",
            "created": 1735470000,
            "model": "gpt-4.1",
            "choices": [
                {
                    "index": 0,
                    "message": {
                        "role": "assistant",
                        "content": content,
                        "refusal": refusal,
                    },
                    "finish_reason": finish_reason,
                }
            ],
            "usage": {"prompt_tokens": 120, "completion_tokens": 60, "total_tokens": 180},
        },
    )


async def test_ekstrakcja_structured_output_i_kolejnosc_pol_schematu() -> None:
    wyslany_payload: dict[str, object] = {}

    def obsluz(request: httpx2.Request) -> httpx2.Response:
        wyslany_payload.update(json.loads(request.content.decode("utf-8")))
        return _odpowiedz_chat(
            content=json.dumps(
                {
                    "uzasadnienie": (
                        "Klient zgłasza błąd HTTP 500 w bramce płatności dla FV/2026/09."
                    ),
                    "kategoria": "awaria_produkcyjna",
                    "priorytet": "P0",
                    "numer_faktury": "FV/2026/09",
                    "wymaga_eskalacji_czlowieka": True,
                }
            )
        )

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(obsluz)) as client:
        ocena = await klasyfikuj_zgloszenie_openai(
            "Pilne! Błąd 500 przy opłacaniu faktury FV/2026/09.",
            api_key="sk-test",
            http_client=client,
        )

    assert isinstance(ocena, OcenaZgloszenia)
    assert ocena.priorytet == "P0"
    assert ocena.numer_faktury == "FV/2026/09"

    # Weryfikacja kolejności pól w wysłanym JSON Schema: uzasadnienie MUSI być przed kategorią
    rf = wyslany_payload["response_format"]
    assert isinstance(rf, dict)
    klucze_pol = list(rf["json_schema"]["schema"]["properties"].keys())
    assert klucze_pol.index("uzasadnienie") < klucze_pol.index("kategoria")
    assert rf["json_schema"]["strict"] is True


async def test_obsluguje_odmowe_refusal() -> None:
    def obsluz(_: httpx2.Request) -> httpx2.Response:
        return _odpowiedz_chat(content=None, refusal="Nie mogę przetworzyć tej treści.")

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(obsluz)) as client:
        with pytest.raises(BladOdmowyModelu, match="Nie mogę przetworzyć"):
            await klasyfikuj_zgloszenie_openai("treść", api_key="sk-test", http_client=client)


async def test_wykrywa_uciecie_odpowiedzi_finish_reason_length() -> None:
    def obsluz(_: httpx2.Request) -> httpx2.Response:
        return _odpowiedz_chat(
            content='{"uzasadnienie": "Ucięty w połowie JSON',
            finish_reason="length",
        )

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(obsluz)) as client:
        with pytest.raises(BladUcieciaOdpowiedzi, match="max_tokens=50"):
            await klasyfikuj_zgloszenie_openai(
                "długie zgłoszenie",
                api_key="sk-test",
                max_tokens=50,
                http_client=client,
            )


def test_mapowanie_budzetow_reasoning_dla_trzech_dostawcow() -> None:
    assert KonfiguracjaRozumowania("openai", "wysoki").parametry_dostawcy() == {
        "reasoning_effort": "high"
    }
    assert KonfiguracjaRozumowania("anthropic", "sredni").parametry_dostawcy() == {
        "thinking": {"type": "enabled", "budget_tokens": 4096}
    }
    assert KonfiguracjaRozumowania("anthropic", "brak").parametry_dostawcy() == {
        "thinking": {"type": "disabled"}
    }
    assert KonfiguracjaRozumowania("google", "niski").parametry_dostawcy() == {
        "thinking_config": {"thinking_budget": 1024}
    }
