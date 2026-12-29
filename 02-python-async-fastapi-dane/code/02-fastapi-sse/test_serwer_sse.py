# plik: 02-fastapi-sse/test_serwer_sse.py
"""Testy serwera FastAPI SSE: lifespan, walidacja Pydantic, streaming i rozłączenie klienta."""

from __future__ import annotations

import json

import httpx
import pytest
from fastapi import Request

from serwer_sse import StanAplikacji, utworz_aplikacje, zaloguj_json


async def test_health_i_lifespan_inicjalizuje_stan() -> None:
    app = utworz_aplikacje()
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            odp = await client.get("/health")

    assert odp.status_code == 200
    assert odp.json()["status"] == "ok"


async def test_chat_stream_wysyla_poprawne_zdarzenia_sse() -> None:
    app = utworz_aplikacje()
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            linie: list[str] = []
            async with client.stream(
                "POST",
                "/v1/chat/stream",
                json={"prompt": "Wytłumacz SSE", "max_tokenow": 4, "opoznienie_tokenu_s": 0.0},
            ) as odp:
                assert odp.status_code == 200
                assert odp.headers["content-type"].startswith("text/event-stream")
                async for linia in odp.aiter_lines():
                    if linia.startswith("data: "):
                        linie.append(linia[6:])

    zdarzenia = [json.loads(x) for x in linie]
    assert len(zdarzenia) == 5  # 4 tokeny + 1 zdarzenie done
    assert zdarzenia[0]["typ"] == "token"
    assert zdarzenia[-1]["typ"] == "done"
    assert zdarzenia[-1]["tokeny_wyjsciowe"] == 4


async def test_rozlaczenie_klienta_zatrzymuje_generacje_i_tnie_koszty(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = utworz_aplikacje()
    licznik_sprawdzen = 0

    async def symuluj_rozlaczenie(self: Request) -> bool:
        nonlocal licznik_sprawdzen
        licznik_sprawdzen += 1
        # Klient rozłącza się po 2 pierwszych tokenach z żądanych 20
        return licznik_sprawdzen > 2

    monkeypatch.setattr(Request, "is_disconnected", symuluj_rozlaczenie)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            odp = await client.post(
                "/v1/chat/stream",
                json={
                    "prompt": "Długa odpowiedź",
                    "max_tokenow": 20,
                    "opoznienie_tokenu_s": 0.0,
                },
            )
        stan: StanAplikacji = app.state.stan
        assert odp.status_code == 200
        assert stan.wygenerowane_tokeny_lacznie == 2
        assert stan.przerwane_strumienie == 1


async def test_odrzucone_nieznane_pole_w_zadaniu_422() -> None:
    app = utworz_aplikacje()
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            odp = await client.post(
                "/v1/chat/stream",
                json={"prompt": "Cześć", "nieznane_pole": 123},
            )
    assert odp.status_code == 422


def test_strukturalne_logowanie_zwraca_poprawny_json() -> None:
    linia = zaloguj_json("test_event", koszt_usd=0.012, model="claude-sonnet")
    parsed = json.loads(linia)
    assert parsed["event"] == "test_event"
    assert parsed["koszt_usd"] == 0.012
