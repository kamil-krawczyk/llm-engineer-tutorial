# plik: 02-realtime-voice-ws/test_voice_server.py
"""Testy buforowania zdań TTS oraz serwera FastAPI WebSocket z obsługą barge-in."""

from __future__ import annotations

from collections.abc import AsyncIterator

from fastapi.testclient import TestClient

from voice_server import app, buforuj_zdania


async def _mock_tokeny() -> AsyncIterator[str]:
    for tok in ["Dzień ", "dobry", ". ", "W czym ", "pomóc", "? ", "Słucham"]:
        yield tok


async def test_buforowanie_zdan_emituje_zdania_przed_koncem_strumienia() -> None:
    zdania = [z async for z in buforuj_zdania(_mock_tokeny())]
    assert zdania == ["Dzień dobry.", "W czym pomóc?", "Słucham"]


def test_websocket_barge_in_natychmiast_przerywa_odtwarzanie_tts() -> None:
    klient = TestClient(app)
    with klient.websocket_connect("/ws/voice") as ws:
        ws.send_json({"type": "user_utterance", "text": "Gdzie jest moja paczka?"})

        # Odbieramy pierwsze zdanie z TTS, po czym użytkownik przerywa wypowiedź bota (barge-in)
        pierwszy = ws.receive_json()
        assert pierwszy["type"] == "tts_chunk"
        assert pierwszy["seq"] == 1

        ws.send_json({"type": "barge_in"})
        odp = ws.receive_json()
        assert odp["type"] == "audio_stopped"
        assert odp["reason"] == "barge_in"
        assert odp["was_active"] is True
