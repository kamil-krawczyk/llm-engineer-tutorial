# plik: 01-multi-provider/test_multi_provider.py
"""Testy integracyjne wszystkich 3 oficjalnych SDK (OpenAI, Anthropic, Gemini) i RouterLLM."""

from __future__ import annotations

import json

import httpx
import httpx2
import pytest
import respx

from multi_provider import (
    AdapterAnthropic,
    AdapterGemini,
    AdapterOpenAI,
    AdapterOpenAIResponses,
    BladTrwalyDostawcy,
    RouterLLM,
    Wiadomosc,
    ZapytanieLLM,
)

PRZYKLADOWE_ZAPYTANIE = ZapytanieLLM(
    system_prompt="Jesteś zwięzłym asystentem technicznym.",
    wiadomosci=[Wiadomosc(rola="user", tresc="Podaj definicję TTFT.")],
    max_tokenow_wyjscia=128,
)


async def test_adapter_openai_parsuje_odpowiedz_i_cached_tokens() -> None:
    wywolania = 0

    def obsluz(request: httpx2.Request) -> httpx2.Response:
        nonlocal wywolania
        wywolania += 1
        assert request.url.path == "/v1/chat/completions"
        return httpx2.Response(
            200,
            json={
                "id": "chatcmpl-test",
                "object": "chat.completion",
                "created": 1735470000,
                "model": "gpt-4.1",
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": "TTFT to czas do 1. tokenu."},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {
                    "prompt_tokens": 2000,
                    "completion_tokens": 100,
                    "total_tokens": 2100,
                    "prompt_tokens_details": {"cached_tokens": 1500},
                },
            },
        )

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(obsluz)) as http_client:
        adapter = AdapterOpenAI(api_key="sk-test", model="gpt-4.1", http_client=http_client)
        odp = await adapter.generuj(PRZYKLADOWE_ZAPYTANIE)

    assert wywolania == 1
    assert odp.dostawca == "openai"
    assert odp.tekst == "TTFT to czas do 1. tokenu."
    assert odp.zuzycie.wejsciowe_pelne == 500
    assert odp.zuzycie.wejsciowe_z_cache == 1500
    # 500*2/1e6 + 1500*0.5/1e6 + 100*8/1e6 = 0.001 + 0.00075 + 0.0008 = 0.00255
    assert odp.koszt_usd == pytest.approx(0.00255)


async def test_adapter_anthropic_wysyla_cache_control_i_parsuje_usage() -> None:
    wyslany_payload: dict[str, object] = {}

    def obsluz(request: httpx2.Request) -> httpx2.Response:
        wyslany_payload.update(json.loads(request.content.decode("utf-8")))
        return httpx2.Response(
            200,
            json={
                "id": "msg_test",
                "type": "message",
                "role": "assistant",
                "model": "claude-sonnet-4-6",
                "content": [{"type": "text", "text": "TTFT mierzy opóźnienie prefill."}],
                "stop_reason": "end_turn",
                "usage": {
                    "input_tokens": 400,
                    "cache_read_input_tokens": 4000,
                    "cache_creation_input_tokens": 0,
                    "output_tokens": 100,
                },
            },
        )

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(obsluz)) as http_client:
        adapter = AdapterAnthropic(
            api_key="sk-ant-test", model="claude-sonnet-4-6", http_client=http_client
        )
        odp = await adapter.generuj(PRZYKLADOWE_ZAPYTANIE)

    system_bloki = wyslany_payload["system"]
    assert isinstance(system_bloki, list)
    assert system_bloki[0]["cache_control"] == {"type": "ephemeral"}
    assert odp.dostawca == "anthropic"
    assert odp.zuzycie.wejsciowe_z_cache == 4000
    # 400*3/1e6 + 4000*0.30/1e6 + 100*15/1e6 = 0.0012 + 0.0012 + 0.0015 = 0.0039
    assert odp.koszt_usd == pytest.approx(0.0039)


@respx.mock
async def test_adapter_gemini_mapuje_system_instruction_i_usage() -> None:
    trasa = respx.post(
        "https://generativelanguage.googleapis.com/v1/models/gemini-2.5-flash:generateContent"
    ).mock(
        return_value=httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "role": "model",
                            "parts": [{"text": "TTFT to Time To First Token."}],
                        },
                        "finishReason": "STOP",
                    }
                ],
                "usageMetadata": {
                    "promptTokenCount": 1000,
                    "cachedContentTokenCount": 800,
                    "candidatesTokenCount": 50,
                    "totalTokenCount": 1050,
                },
            },
        )
    )

    async with httpx.AsyncClient() as http_client:
        adapter = AdapterGemini(
            api_key="AIza-test", model="gemini-2.5-flash", http_client=http_client
        )
        odp = await adapter.generuj(PRZYKLADOWE_ZAPYTANIE)

    assert trasa.call_count == 1
    wyslane = json.loads(trasa.calls[0].request.content.decode("utf-8"))
    assert wyslane["systemInstruction"]["parts"][0]["text"] == PRZYKLADOWE_ZAPYTANIE.system_prompt
    assert odp.dostawca == "google"
    assert odp.zuzycie.wejsciowe_pelne == 200
    assert odp.zuzycie.wejsciowe_z_cache == 800


@respx.mock
async def test_router_przelacza_claude_429_na_gemini_503_na_openai_200() -> None:
    def obsluz_httpx2(request: httpx2.Request) -> httpx2.Response:
        if request.url.host == "api.anthropic.com":
            return httpx2.Response(429, json={"type": "error", "error": {"type": "rate_limit"}})
        return httpx2.Response(
            200,
            json={
                "id": "chatcmpl-fallback",
                "object": "chat.completion",
                "created": 1735470000,
                "model": "gpt-4.1",
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": "Obsłużono przez fallback!"},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120},
            },
        )

    respx.post(
        "https://generativelanguage.googleapis.com/v1/models/gemini-2.5-flash:generateContent"
    ).mock(
        return_value=httpx.Response(
            503, json={"error": {"code": 503, "message": "Overloaded", "status": "UNAVAILABLE"}}
        )
    )

    async with (
        httpx2.AsyncClient(transport=httpx2.MockTransport(obsluz_httpx2)) as h2_client,
        httpx.AsyncClient() as h1_client,
    ):
        router = RouterLLM(
            [
                AdapterAnthropic("sk-ant-test", http_client=h2_client),
                AdapterGemini("AIza-test", http_client=h1_client),
                AdapterOpenAI("sk-test", http_client=h2_client),
            ]
        )
        odp = await router.generuj(PRZYKLADOWE_ZAPYTANIE)

    assert odp.dostawca == "openai"
    assert odp.tekst == "Obsłużono przez fallback!"
    assert router.ostatnia_sciezka_prob == [
        "anthropic:claude-sonnet-4-6",
        "google:gemini-2.5-flash",
        "openai:gpt-4.1",
    ]
    assert router.laczny_koszt_usd > 0.0


async def test_router_nie_maskuje_bledu_400_fallbackiem() -> None:
    wywolania_openai = 0

    def obsluz_httpx2(request: httpx2.Request) -> httpx2.Response:
        nonlocal wywolania_openai
        if request.url.host == "api.anthropic.com":
            return httpx2.Response(
                400, json={"type": "error", "error": {"type": "invalid_request_error"}}
            )
        wywolania_openai += 1
        return httpx2.Response(200, json={})

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(obsluz_httpx2)) as h2_client:
        router = RouterLLM(
            [
                AdapterAnthropic("sk-ant-test", http_client=h2_client),
                AdapterOpenAI("sk-test", http_client=h2_client),
            ]
        )
        with pytest.raises(BladTrwalyDostawcy, match="HTTP 400"):
            await router.generuj(PRZYKLADOWE_ZAPYTANIE)

    assert wywolania_openai == 0


async def test_adapter_openai_responses_api_ustawia_store_false_i_parsuje_usage() -> None:
    wyslany: dict[str, object] = {}

    def obsluz(request: httpx2.Request) -> httpx2.Response:
        assert request.url.path == "/v1/responses"
        wyslany.update(json.loads(request.content.decode("utf-8")))
        return httpx2.Response(
            200,
            json={
                "id": "resp_test_01",
                "object": "response",
                "created_at": 1735470000,
                "status": "completed",
                "model": "gpt-4.1",
                "error": None,
                "incomplete_details": None,
                "instructions": PRZYKLADOWE_ZAPYTANIE.system_prompt,
                "max_output_tokens": 128,
                "parallel_tool_calls": True,
                "temperature": 0.0,
                "tool_choice": "auto",
                "tools": [],
                "top_p": 1.0,
                "output": [
                    {
                        "id": "msg_resp_01",
                        "type": "message",
                        "status": "completed",
                        "role": "assistant",
                        "content": [
                            {
                                "type": "output_text",
                                "text": "Responses API zastępuje Chat Completions.",
                                "annotations": [],
                            }
                        ],
                    }
                ],
                "usage": {
                    "input_tokens": 1200,
                    "input_tokens_details": {"cached_tokens": 1000},
                    "output_tokens": 50,
                    "output_tokens_details": {"reasoning_tokens": 0},
                    "total_tokens": 1250,
                },
            },
        )

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(obsluz)) as http_client:
        adapter = AdapterOpenAIResponses(
            api_key="sk-test", model="gpt-4.1", http_client=http_client
        )
        odp = await adapter.generuj(PRZYKLADOWE_ZAPYTANIE)

    assert wyslany["store"] is False
    assert wyslany["instructions"] == PRZYKLADOWE_ZAPYTANIE.system_prompt
    assert odp.tekst == "Responses API zastępuje Chat Completions."
    assert odp.zuzycie.wejsciowe_pelne == 200
    assert odp.zuzycie.wejsciowe_z_cache == 1000
    # 200*2/1e6 + 1000*0.5/1e6 + 50*8/1e6 = 0.0004 + 0.0005 + 0.0004 = 0.0013
    assert odp.koszt_usd == pytest.approx(0.0013)
