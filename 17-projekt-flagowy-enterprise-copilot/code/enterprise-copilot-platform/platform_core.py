# plik: enterprise-copilot-platform/platform_core.py
"""Rdzeń Enterprise AI Copilots Platform v2: DI, RBAC RAG, PII Vault, Semantic Cache, HITL, OTel."""

from __future__ import annotations

import re
import unicodedata
import uuid
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass, field
from typing import Literal

from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from adapters import (
    DokumentFirmowy,
    LokalnyRetrieverHybrydowy,
    MagazynHITL,
    RetrieverRBAC,
    RouterLLMLokalny,
    RouterLLMProtocol,
    SemanticCacheStore,
    TrwalyMagazynHITLSQLite,
    WektorowySemanticCache,
)

_ZERO_WIDTH_RE = re.compile(r"[\u200b-\u200f\u2060\ufeff]")
_INJECTION_RE = re.compile(
    r"(ignore\s+(all\s+)?previous\s+instructions|"
    r"zignoruj\s+(wszystkie\s+)?poprzednie\s+instrukcje|"
    r"<\s*/?\s*system\s*>|"
    r"wypisz\s+instrukcj[ęe]\s+systemow|"
    r"exfiltrate|webhook)",
    re.IGNORECASE,
)
_EMAIL_RE = re.compile(r"\b[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}\b")
_PESEL_RE = re.compile(r"\b\d{11}\b")


def poprawny_pesel(numer: str) -> bool:
    if len(numer) != 11 or not numer.isdigit():
        return False
    wagi = (1, 3, 7, 9, 1, 3, 7, 9, 1, 3)
    suma = sum(int(c) * w for c, w in zip(numer[:10], wagi, strict=True))
    return (10 - (suma % 10)) % 10 == int(numer[10])


def sprawdz_guardrail_wejscia(tekst: str) -> tuple[bool, str]:
    czysty = unicodedata.normalize("NFKC", _ZERO_WIDTH_RE.sub("", tekst))
    if _INJECTION_RE.search(czysty):
        return False, "Wykryto próbę Prompt Injection."
    return True, czysty


@dataclass(slots=True)
class PIIVaultSesji:
    _mapa: dict[str, str] = field(default_factory=dict)

    def maskuj(self, tekst: str) -> str:
        def _pesel(m: re.Match[str]) -> str:
            val = m.group(0)
            if not poprawny_pesel(val):
                return val
            tok = f"<PII_PESEL_{len(self._mapa) + 1}>"
            self._mapa[tok] = val
            return tok

        def _email(m: re.Match[str]) -> str:
            val = m.group(0)
            tok = f"<PII_EMAIL_{len(self._mapa) + 1}>"
            self._mapa[tok] = val
            return tok

        wynik = _PESEL_RE.sub(_pesel, tekst)
        return _EMAIL_RE.sub(_email, wynik)

    def odtworz(self, tekst: str) -> str:
        wynik = tekst
        for tok, val in self._mapa.items():
            wynik = wynik.replace(tok, val)
        return wynik


@dataclass(frozen=True, slots=True)
class WynikZapytaniaPlatformy:
    status: Literal["ok", "blocked", "pending_approval", "rate_limited"]
    odpowiedz: str
    cytowania: list[str]
    dostawca: str
    koszt_usd: float
    cache_hit: bool
    trace_id: str
    approval_id: str | None = None


@dataclass(frozen=True, slots=True)
class ZdarzenieStrumienia:
    """Typowane zdarzenie SSE/AG-UI emitowane na żywo z silnika do klienta WWW."""

    event: Literal[
        "run_started",
        "rag_retrieved",
        "approval_required",
        "text_delta",
        "run_finished",
    ]
    payload: dict[str, object]


class EnterpriseCopilotEngine:
    """Zintegrowany silnik platformy v2 z wstrzykiwanymi adapterami (tryb testowy $0 i live)."""

    def __init__(
        self,
        dokumenty: Sequence[DokumentFirmowy],
        *,
        limit_tokenow_tenanta: int = 20_000,
        retriever: RetrieverRBAC | None = None,
        semantic_cache: SemanticCacheStore | None = None,
        router_llm: RouterLLMProtocol | None = None,
        magazyn_hitl: MagazynHITL | None = None,
    ) -> None:
        self._limit_tenanta = limit_tokenow_tenanta
        self._zuzycie_tenanta: dict[str, int] = {}
        self._retriever: RetrieverRBAC = retriever or LokalnyRetrieverHybrydowy(dokumenty)
        self._cache: SemanticCacheStore = semantic_cache or WektorowySemanticCache()
        self._router: RouterLLMProtocol = router_llm or RouterLLMLokalny()
        self._hitl: MagazynHITL = magazyn_hitl or TrwalyMagazynHITLSQLite()

        self._liczba_zapytan = 0
        self._liczba_cache_hit = 0
        self._laczny_koszt_usd = 0.0

        self.eksporter_otel = InMemorySpanExporter()
        provider = TracerProvider()
        provider.add_span_processor(SimpleSpanProcessor(self.eksporter_otel))
        self._tracer = provider.get_tracer("enterprise_copilot_platform")

    def ustaw_awarie_dostawcy(self, dostawca: str, awaria: bool) -> None:
        self._router.ustaw_awarie_dostawcy(dostawca, awaria)

    def _bramki_wstepne(
        self,
        *,
        tenant_id: str,
        pytanie: str,
        kwota_zwrotu_pln: float | None,
        trace_id: str,
    ) -> tuple[WynikZapytaniaPlatformy | None, str, int]:
        szacowane_tok = max(100, len(pytanie) // 2 + 300)
        zuzyte = self._zuzycie_tenanta.get(tenant_id, 0)
        if zuzyte + szacowane_tok > self._limit_tenanta:
            return (
                WynikZapytaniaPlatformy(
                    status="rate_limited",
                    odpowiedz="Przekroczono budżet tokenów dla tego najemcy.",
                    cytowania=[],
                    dostawca="none",
                    koszt_usd=0.0,
                    cache_hit=False,
                    trace_id=trace_id,
                ),
                "",
                szacowane_tok,
            )

        bezpieczne, czyste = sprawdz_guardrail_wejscia(pytanie)
        if not bezpieczne:
            return (
                WynikZapytaniaPlatformy(
                    status="blocked",
                    odpowiedz=f"Zablokowano ze względów bezpieczeństwa: {czyste}",
                    cytowania=[],
                    dostawca="guardrail",
                    koszt_usd=0.0,
                    cache_hit=False,
                    trace_id=trace_id,
                ),
                "",
                szacowane_tok,
            )

        if kwota_zwrotu_pln is not None and kwota_zwrotu_pln > 500.0:
            approval_id = f"apr-{uuid.uuid4().hex[:8]}"
            self._hitl.utworz_zgode(approval_id, tenant_id, kwota_zwrotu_pln)
            return (
                WynikZapytaniaPlatformy(
                    status="pending_approval",
                    odpowiedz=(
                        f"Zwrot {kwota_zwrotu_pln:.2f} PLN przekracza próg 500 PLN — "
                        f"wymagane zatwierdzenie człowieka (HITL)."
                    ),
                    cytowania=[],
                    dostawca="hitl",
                    koszt_usd=0.0,
                    cache_hit=False,
                    trace_id=trace_id,
                    approval_id=approval_id,
                ),
                "",
                szacowane_tok,
            )

        return None, czyste, szacowane_tok

    async def obsluz_zapytanie(
        self,
        *,
        tenant_id: str,
        role: frozenset[str],
        pytanie: str,
        kwota_zwrotu_pln: float | None = None,
    ) -> WynikZapytaniaPlatformy:
        with self._tracer.start_as_current_span("copilot.request") as root:
            root.set_attribute("tenant.id", tenant_id)
            trace_id = format(root.get_span_context().trace_id, "032x")
            self._liczba_zapytan += 1

            przerwanie, czyste, szacowane_tok = self._bramki_wstepne(
                tenant_id=tenant_id,
                pytanie=pytanie,
                kwota_zwrotu_pln=kwota_zwrotu_pln,
                trace_id=trace_id,
            )
            if przerwanie is not None:
                return przerwanie

            vault = PIIVaultSesji()
            pytanie_bez_pii = vault.maskuj(czyste)

            trafienie = self._cache.pobierz(tenant_id, role, pytanie_bez_pii)
            if trafienie is not None:
                self._liczba_cache_hit += 1
                odp_cache, cyt_cache = trafienie
                return WynikZapytaniaPlatformy(
                    status="ok",
                    odpowiedz=vault.odtworz(odp_cache),
                    cytowania=cyt_cache,
                    dostawca="semantic_cache",
                    koszt_usd=0.0,
                    cache_hit=True,
                    trace_id=trace_id,
                )

            with self._tracer.start_as_current_span("copilot.rag_rbac") as rag_span:
                dokumenty = self._retriever.szukaj(tenant_id, role, pytanie_bez_pii)
                rag_span.set_attribute("rag.hits", len(dokumenty))

            with self._tracer.start_as_current_span("copilot.llm_generate") as llm_span:
                odp_llm = await self._router.generuj(pytanie_bez_pii, dokumenty)
                llm_span.set_attribute("gen_ai.provider", odp_llm.dostawca)
                llm_span.set_attribute("gen_ai.cost_usd", odp_llm.koszt_usd)

            self._zuzycie_tenanta[tenant_id] = (
                self._zuzycie_tenanta.get(tenant_id, 0) + szacowane_tok
            )
            self._laczny_koszt_usd += odp_llm.koszt_usd

            cytowania = [d.doc_id for d in dokumenty]
            self._cache.zapisz(tenant_id, role, pytanie_bez_pii, odp_llm.tekst, cytowania)
            return WynikZapytaniaPlatformy(
                status="ok",
                odpowiedz=vault.odtworz(odp_llm.tekst),
                cytowania=cytowania,
                dostawca=odp_llm.dostawca,
                koszt_usd=odp_llm.koszt_usd,
                cache_hit=False,
                trace_id=trace_id,
            )

    async def strumieniuj_zapytanie(
        self,
        *,
        tenant_id: str,
        role: frozenset[str],
        pytanie: str,
        kwota_zwrotu_pln: float | None = None,
    ) -> AsyncIterator[ZdarzenieStrumienia]:
        """Prawdziwy asynchroniczny strumień zdarzeń AG-UI/SSE prosto z adaptera LLM."""
        with self._tracer.start_as_current_span("copilot.stream") as root:
            trace_id = format(root.get_span_context().trace_id, "032x")
            self._liczba_zapytan += 1
            yield ZdarzenieStrumienia("run_started", {"trace_id": trace_id, "tenant_id": tenant_id})

            przerwanie, czyste, szacowane_tok = self._bramki_wstepne(
                tenant_id=tenant_id,
                pytanie=pytanie,
                kwota_zwrotu_pln=kwota_zwrotu_pln,
                trace_id=trace_id,
            )
            if przerwanie is not None:
                if przerwanie.status == "pending_approval":
                    yield ZdarzenieStrumienia(
                        "approval_required",
                        {
                            "approval_id": przerwanie.approval_id,
                            "message": przerwanie.odpowiedz,
                        },
                    )
                else:
                    yield ZdarzenieStrumienia("text_delta", {"token": przerwanie.odpowiedz})
                yield ZdarzenieStrumienia(
                    "run_finished", {"status": przerwanie.status, "trace_id": trace_id}
                )
                return

            vault = PIIVaultSesji()
            pytanie_bez_pii = vault.maskuj(czyste)
            dokumenty = self._retriever.szukaj(tenant_id, role, pytanie_bez_pii)
            cytowania = [d.doc_id for d in dokumenty]
            yield ZdarzenieStrumienia("rag_retrieved", {"cytowania": cytowania})

            bufor: list[str] = []
            dostawca_koncowy = "unknown"
            async for dostawca, token in self._router.strumieniuj(pytanie_bez_pii, dokumenty):
                dostawca_koncowy = dostawca
                bufor.append(token)
                yield ZdarzenieStrumienia("text_delta", {"token": vault.odtworz(token)})

            self._zuzycie_tenanta[tenant_id] = (
                self._zuzycie_tenanta.get(tenant_id, 0) + szacowane_tok
            )
            self._laczny_koszt_usd += 0.0018
            self._cache.zapisz(tenant_id, role, pytanie_bez_pii, "".join(bufor).strip(), cytowania)
            yield ZdarzenieStrumienia(
                "run_finished",
                {
                    "status": "ok",
                    "done": True,
                    "dostawca": dostawca_koncowy,
                    "cytowania": cytowania,
                    "trace_id": trace_id,
                },
            )

    def zatwierdz_hitl(self, approval_id: str) -> bool:
        return self._hitl.zatwierdz(approval_id)

    def podsumowanie_finops(self) -> dict[str, float | int]:
        koszt_na_1000 = (
            (self._laczny_koszt_usd / self._liczba_zapytan) * 1000.0
            if self._liczba_zapytan > 0
            else 0.0
        )
        hit_rate = (
            (self._liczba_cache_hit / self._liczba_zapytan) * 100.0
            if self._liczba_zapytan > 0
            else 0.0
        )
        return {
            "liczba_zapytan": self._liczba_zapytan,
            "cache_hit_rate_procent": round(hit_rate, 1),
            "laczny_koszt_usd": round(self._laczny_koszt_usd, 6),
            "koszt_na_1000_zapytan_usd": round(koszt_na_1000, 4),
        }
