# plik: 01-tracing-otel/tracing_llm.py
"""Instrumentacja drzewa spanów OpenTelemetry (GenAI conventions) pod Langfuse / OTLP."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter


@dataclass(frozen=True, slots=True)
class WynikSledzonegoZapytania:
    odpowiedz: str
    trace_id: str
    koszt_usd: float


def utworz_tracer_testowy() -> tuple[trace.Tracer, InMemorySpanExporter]:
    """Konfiguruje lekki TracerProvider OTel zapisujący spany w pamięci (zero sieci w CI)."""
    eksporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(eksporter))
    return provider.get_tracer("llm_engineer.rag_service"), eksporter


def obsluz_zapytanie_ze_sledzeniem(
    tracer: trace.Tracer,
    *,
    session_id: str,
    user_id: str,
    prompt_version: str,
    pytanie: str,
    dokumenty: list[str],
) -> WynikSledzonegoZapytania:
    """Tworzy hierarchiczny trace: root `rag_request` -> `retrieval` + `llm_generate`."""
    with tracer.start_as_current_span("rag_request") as root_span:
        root_span.set_attribute("session.id", session_id)
        root_span.set_attribute("user.id", user_id)
        root_span.set_attribute("prompt.version", prompt_version)

        with tracer.start_as_current_span("retrieval") as ret_span:
            ret_span.set_attribute("rag.query_len", len(pytanie))
            ret_span.set_attribute("rag.docs_returned", len(dokumenty))

        with tracer.start_as_current_span("llm_generate") as llm_span:
            tokeny_in = 400 + sum(len(d) // 4 for d in dokumenty)
            tokeny_out = 80
            koszt = round((tokeny_in / 1_000_000) * 3.0 + (tokeny_out / 1_000_000) * 15.0, 6)
            llm_span.set_attribute("gen_ai.request.model", "claude-sonnet-4-6")
            llm_span.set_attribute("gen_ai.usage.input_tokens", tokeny_in)
            llm_span.set_attribute("gen_ai.usage.output_tokens", tokeny_out)
            llm_span.set_attribute("gen_ai.cost_usd", koszt)
            odpowiedz = f"Odpowiedź na podstawie {len(dokumenty)} źródeł [1]."

        root_span.set_attribute("gen_ai.total_cost_usd", koszt)
        trace_id = format(root_span.get_span_context().trace_id, "032x")
        return WynikSledzonegoZapytania(odpowiedz=odpowiedz, trace_id=trace_id, koszt_usd=koszt)


def podsumuj_taksonomie_bledow(etykiety_awarii: list[str]) -> list[tuple[str, int, float]]:
    """Zlicza i sortuje tryby awarii (Error Analysis), aby priorytetyzować poprawki wg wpływu."""
    if not etykiety_awarii:
        return []
    lacznie = len(etykiety_awarii)
    licznik = Counter(etykiety_awarii)
    return [
        (kategoria, ile, round((ile / lacznie) * 100.0, 1))
        for kategoria, ile in licznik.most_common()
    ]
