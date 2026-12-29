# plik: 02-fastapi-sse/serwer_sse.py
"""Produkcyjny serwer FastAPI ze streamingiem SSE, semaforem i detekcją rozłączenia klienta."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

logger = logging.getLogger("llm_sse_api")


def zaloguj_json(zdarzenie: str, **pola: object) -> str:
    """Buduje strukturalny wpis logu JSON (łatwy do parsowania przez ELK/Datadog/Loki)."""
    rekord: dict[str, object] = {"event": zdarzenie, **pola}
    linia = json.dumps(rekord, ensure_ascii=False)
    logger.info(linia)
    return linia


class ZapytanieCzatu(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prompt: str = Field(min_length=1, max_length=4000)
    max_tokenow: int = Field(default=6, ge=1, le=200)
    opoznienie_tokenu_s: float = Field(default=0.01, ge=0.0, le=1.0)


class StanAplikacji:
    """Współdzielony stan cyklu życia aplikacji zarządzany w `lifespan`."""

    def __init__(self, max_rownoleglych: int = 5) -> None:
        self.semafor = asyncio.Semaphore(max_rownoleglych)
        self.wygenerowane_tokeny_lacznie: int = 0
        self.przerwane_strumienie: int = 0
        self.aktywny: bool = False


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Nowoczesny cykl życia FastAPI (zastępuje przestarzałe `on_event`)."""
    stan = StanAplikacji(max_rownoleglych=5)
    stan.aktywny = True
    app.state.stan = stan
    zaloguj_json("server_start", max_rownoleglych=5)
    try:
        yield
    finally:
        stan.aktywny = False
        zaloguj_json(
            "server_stop",
            wygenerowane_tokeny=stan.wygenerowane_tokeny_lacznie,
            przerwane_strumienie=stan.przerwane_strumienie,
        )


def pobierz_stan(request: Request) -> StanAplikacji:
    """Dependency Injection: pobiera współdzielony stan zainicjowany w `lifespan`."""
    stan: StanAplikacji = request.app.state.stan
    return stan


def utworz_aplikacje() -> FastAPI:
    app = FastAPI(title="LLM SSE Streaming Gateway", lifespan=lifespan)

    @app.get("/health")
    async def health(stan: Annotated[StanAplikacji, Depends(pobierz_stan)]) -> dict[str, object]:
        return {
            "status": "ok" if stan.aktywny else "shutting_down",
            "przerwane_strumienie": stan.przerwane_strumienie,
        }

    @app.post("/v1/chat/stream")
    async def chat_stream(
        zadanie: ZapytanieCzatu,
        request: Request,
        stan: Annotated[StanAplikacji, Depends(pobierz_stan)],
    ) -> StreamingResponse:
        async def generator_sse() -> AsyncIterator[str]:
            start = time.perf_counter()
            wygenerowano = 0
            async with stan.semafor:
                for idx in range(zadanie.max_tokenow):
                    # Krytyczna oszczędność kosztów: sprawdź, czy klient nadal słucha!
                    if await request.is_disconnected():
                        stan.przerwane_strumienie += 1
                        zaloguj_json(
                            "client_disconnected",
                            wygenerowane_tokeny=wygenerowano,
                            zaoszczedzone_tokeny=zadanie.max_tokenow - wygenerowano,
                        )
                        return

                    if zadanie.opoznienie_tokenu_s > 0:
                        await asyncio.sleep(zadanie.opoznienie_tokenu_s)

                    wygenerowano += 1
                    stan.wygenerowane_tokeny_lacznie += 1
                    payload = json.dumps(
                        {"typ": "token", "idx": idx, "tekst": f"tok_{idx}"},
                        ensure_ascii=False,
                    )
                    yield f"event: token\ndata: {payload}\n\n"

                czas_ms = round((time.perf_counter() - start) * 1000.0, 2)
                koniec = json.dumps(
                    {"typ": "done", "tokeny_wyjsciowe": wygenerowano, "czas_ms": czas_ms},
                    ensure_ascii=False,
                )
                zaloguj_json("stream_completed", tokeny=wygenerowano, czas_ms=czas_ms)
                yield f"event: done\ndata: {koniec}\n\n"

        return StreamingResponse(
            generator_sse(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    return app


app = utworz_aplikacje()
