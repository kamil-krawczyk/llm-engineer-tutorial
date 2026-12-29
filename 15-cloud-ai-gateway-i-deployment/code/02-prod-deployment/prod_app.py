# plik: 02-prod-deployment/prod_app.py
"""Produkcyjny serwis FastAPI AI: /healthz, /readyz, stan draining i graceful shutdown dla SSE."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass

from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse


@dataclass
class StanUslugiAI:
    gotowa: bool = True
    zamykanie: bool = False
    aktywne_strumienie: int = 0
    zaleznosci_ok: bool = True


def utworz_serwis_produkcyjny(stan: StanUslugiAI | None = None) -> FastAPI:
    """Tworzy aplikację z sondami Kubernetes (/healthz, /readyz) i bezpiecznym domykaniem SSE."""
    stan_uslugi = stan or StanUslugiAI()

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        stan_uslugi.gotowa = True
        stan_uslugi.zamykanie = False
        yield
        # Graceful shutdown: najpierw odetnij nowy ruch w /readyz, potem poczekaj na strumienie
        stan_uslugi.zamykanie = True
        stan_uslugi.gotowa = False
        for _ in range(20):
            if stan_uslugi.aktywne_strumienie <= 0:
                break
            await asyncio.sleep(0.05)

    app = FastAPI(title="Production AI Service", lifespan=lifespan)
    app.state.stan = stan_uslugi

    @app.get("/healthz")
    def liveness() -> dict[str, str]:
        """Liveness probe: zawsze szybki 200, dopóki proces Pythona żyje."""
        return {"status": "alive"}

    @app.get("/readyz")
    def readiness() -> dict[str, object]:
        """Readiness probe: zwraca 503 podczas zamykania lub awarii DB/Redis/Qdrant."""
        if stan_uslugi.zamykanie or not stan_uslugi.gotowa or not stan_uslugi.zaleznosci_ok:
            raise HTTPException(
                status_code=503,
                detail={
                    "status": "not_ready",
                    "draining": stan_uslugi.zamykanie,
                    "dependencies_ok": stan_uslugi.zaleznosci_ok,
                },
            )
        return {"status": "ready", "active_streams": stan_uslugi.aktywne_strumienie}

    @app.get("/v1/stream")
    async def stream_tokens(pytanie: str = "ping") -> StreamingResponse:
        if stan_uslugi.zamykanie:
            raise HTTPException(status_code=503, detail="Serwer w trakcie zamykania (draining).")

        async def generator() -> AsyncIterator[str]:
            stan_uslugi.aktywne_strumienie += 1
            try:
                for tok in ("Odpowiedź", "na:", pytanie):
                    yield f"data: {tok}\n\n"
                yield "data: [DONE]\n\n"
            finally:
                stan_uslugi.aktywne_strumienie -= 1

        return StreamingResponse(generator(), media_type="text/event-stream")

    return app
