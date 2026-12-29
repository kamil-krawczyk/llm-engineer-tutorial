# plik: 02-realtime-voice-ws/voice_server.py
"""Realtime Voice Agent: buforowanie zdań pod streaming TTS i FastAPI WebSocket z barge-in."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import suppress

from fastapi import FastAPI, WebSocket, WebSocketDisconnect

app = FastAPI(title="Realtime Voice Agent (WebSocket + Barge-in)")


async def buforuj_zdania(strumien_tokenow: AsyncIterator[str]) -> AsyncIterator[str]:
    """Grupuje tokeny LLM w pełne zdania, aby TTS mógł zacząć mówić po < 500 ms."""
    bufor = ""
    async for token in strumien_tokenow:
        bufor += token
        while True:
            indeksy = [bufor.find(znak) for znak in (".", "?", "!") if znak in bufor]
            if not indeksy:
                break
            koniec = min(indeksy)
            zdanie = bufor[: koniec + 1].strip()
            bufor = bufor[koniec + 1 :]
            if zdanie:
                yield zdanie
    reszta = bufor.strip()
    if reszta:
        yield reszta


async def _strumien_odpowiedzi_tts(
    ws: WebSocket,
    zdania: list[str],
    opoznienie_klatki_s: float = 0.03,
) -> None:
    """Wysyła kolejne zdania (klatki TTS) na WebSocket; przerywa natychmiast przy CancelledError."""
    for indeks, zdanie in enumerate(zdania, start=1):
        await asyncio.sleep(opoznienie_klatki_s)
        await ws.send_json({"type": "tts_chunk", "seq": indeks, "text": zdanie})
    await ws.send_json({"type": "tts_done"})


@app.websocket("/ws/voice")
async def voice_endpoint(ws: WebSocket) -> None:
    """Obsługuje dwukierunkowy kanał głosowy z natychmiastowym przerywaniem (barge-in)."""
    await ws.accept()
    aktywne_zadanie: asyncio.Task[None] | None = None

    try:
        while True:
            zdarzenie = await ws.receive_json()
            typ = zdarzenie.get("type")

            if typ == "user_utterance":
                # Nowa wypowiedź anuluje ewentualną poprzednią odpowiedź bota
                if aktywne_zadanie is not None and not aktywne_zadanie.done():
                    aktywne_zadanie.cancel()
                    with suppress(asyncio.CancelledError):
                        await aktywne_zadanie

                zdania = [
                    "Sprawdzam status twojego zamówienia.",
                    "Paczka została nadana dziś rano.",
                    "Kurier doręczy ją jutro do południa.",
                ]
                aktywne_zadanie = asyncio.create_task(_strumien_odpowiedzi_tts(ws, zdania))

            elif typ == "barge_in":
                # Użytkownik wszedł w słowo (VAD) -> natychmiast zatrzymaj generację i TTS!
                przerwano = False
                if aktywne_zadanie is not None and not aktywne_zadanie.done():
                    aktywne_zadanie.cancel()
                    with suppress(asyncio.CancelledError):
                        await aktywne_zadanie
                    przerwano = True
                await ws.send_json(
                    {"type": "audio_stopped", "reason": "barge_in", "was_active": przerwano}
                )
    except WebSocketDisconnect:
        if aktywne_zadanie is not None and not aktywne_zadanie.done():
            aktywne_zadanie.cancel()
