# plik: enterprise-copilot-platform/app.py
"""Aplikacja FastAPI v2: Enterprise AI Copilots Platform (AG-UI SSE, HITL, /healthz, /readyz)."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from adapters import DokumentFirmowy
from platform_core import EnterpriseCopilotEngine

DOMYSLNA_BAZA_WIEDZY: list[DokumentFirmowy] = [
    DokumentFirmowy(
        doc_id="DOC-SLA-01",
        tenant_id="acme",
        allowed_roles=frozenset({"support", "engineering", "finance"}),
        tresc="Czas reakcji SLA P0 dla klientów Enterprise wynosi 15 minut.",
    ),
    DokumentFirmowy(
        doc_id="DOC-HR-99",
        tenant_id="acme",
        allowed_roles=frozenset({"hr", "board"}),
        tresc="Budżet premiowy zarządu na 2026 rok wynosi 2 400 000 PLN.",
    ),
    DokumentFirmowy(
        doc_id="DOC-BETA-01",
        tenant_id="beta",
        allowed_roles=frozenset({"support"}),
        tresc="Polityka zwrotów Beta Corp: zwrot możliwy do 30 dni od zakupu.",
    ),
]


class ZadanieCzatu(BaseModel):
    pytanie: str = Field(min_length=2)
    kwota_zwrotu_pln: float | None = Field(default=None, ge=0.0)


@dataclass
class StanRuntime:
    zamykanie: bool = False
    zaleznosci_ok: bool = True
    aktywne_strumienie: int = 0


def utworz_aplikacje(
    silnik: EnterpriseCopilotEngine | None = None,
    stan_runtime: StanRuntime | None = None,
) -> FastAPI:
    """Fabryka aplikacji FastAPI gotowa na Kubernetes (/healthz, /readyz, graceful shutdown)."""
    engine = silnik or EnterpriseCopilotEngine(DOMYSLNA_BAZA_WIEDZY)
    runtime = stan_runtime or StanRuntime()

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        runtime.zamykanie = False
        yield
        runtime.zamykanie = True
        for _ in range(20):
            if runtime.aktywne_strumienie <= 0:
                break
            await asyncio.sleep(0.05)

    app = FastAPI(title="Enterprise AI Copilots Platform v2", lifespan=lifespan)
    app.state.engine = engine
    app.state.runtime = runtime

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "alive"}

    @app.get("/readyz")
    def readyz() -> dict[str, object]:
        if runtime.zamykanie or not runtime.zaleznosci_ok:
            raise HTTPException(status_code=503, detail="Platforma nie jest gotowa na ruch.")
        return {"status": "ready", "active_streams": runtime.aktywne_strumienie}

    @app.post("/v1/chat")
    async def chat(
        body: ZadanieCzatu,
        x_tenant_id: str = Header(default="acme"),
        x_user_roles: str = Header(default="support"),
    ) -> dict[str, object]:
        role = frozenset(r.strip() for r in x_user_roles.split(",") if r.strip())
        wynik = await engine.obsluz_zapytanie(
            tenant_id=x_tenant_id,
            role=role,
            pytanie=body.pytanie,
            kwota_zwrotu_pln=body.kwota_zwrotu_pln,
        )
        if wynik.status == "rate_limited":
            raise HTTPException(status_code=429, detail=wynik.odpowiedz)
        return {
            "status": wynik.status,
            "odpowiedz": wynik.odpowiedz,
            "cytowania": wynik.cytowania,
            "dostawca": wynik.dostawca,
            "koszt_usd": wynik.koszt_usd,
            "cache_hit": wynik.cache_hit,
            "trace_id": wynik.trace_id,
            "approval_id": wynik.approval_id,
        }

    @app.post("/v1/chat/stream")
    async def chat_stream(
        body: ZadanieCzatu,
        x_tenant_id: str = Header(default="acme"),
        x_user_roles: str = Header(default="support"),
    ) -> StreamingResponse:
        if runtime.zamykanie:
            raise HTTPException(status_code=503, detail="Serwer w trakcie zamykania (draining).")
        role = frozenset(r.strip() for r in x_user_roles.split(",") if r.strip())

        async def generator_sse() -> AsyncIterator[str]:
            runtime.aktywne_strumienie += 1
            try:
                async for ev in engine.strumieniuj_zapytanie(
                    tenant_id=x_tenant_id,
                    role=role,
                    pytanie=body.pytanie,
                    kwota_zwrotu_pln=body.kwota_zwrotu_pln,
                ):
                    dane = json.dumps(ev.payload, ensure_ascii=False)
                    yield f"event: {ev.event}\ndata: {dane}\n\n"
            finally:
                runtime.aktywne_strumienie -= 1

        return StreamingResponse(generator_sse(), media_type="text/event-stream")

    @app.post("/v1/approvals/{approval_id}/confirm")
    def confirm_hitl(approval_id: str) -> dict[str, object]:
        if not engine.zatwierdz_hitl(approval_id):
            raise HTTPException(status_code=404, detail="Nie znaleziono oczekującej zgody HITL.")
        return {"approval_id": approval_id, "status": "approved"}

    @app.get("/v1/finops/summary")
    def finops_summary() -> dict[str, float | int]:
        return engine.podsumowanie_finops()

    return app
