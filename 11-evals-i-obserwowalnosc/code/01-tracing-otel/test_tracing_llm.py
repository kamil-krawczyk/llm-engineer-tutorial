# plik: 01-tracing-otel/test_tracing_llm.py
"""Testy drzewa spanów OpenTelemetry (relacje parent-child, atrybuty GenAI) i Error Analysis."""

from __future__ import annotations

from tracing_llm import (
    obsluz_zapytanie_ze_sledzeniem,
    podsumuj_taksonomie_bledow,
    utworz_tracer_testowy,
)


def test_drzewo_spanow_otel_zachowuje_hierarchie_i_atrybuty_kosztu() -> None:
    tracer, eksporter = utworz_tracer_testowy()
    wynik = obsluz_zapytanie_ze_sledzeniem(
        tracer,
        session_id="sess-77",
        user_id="u-42",
        prompt_version="rag_v2@a1b2c3",
        pytanie="Jaki jest czas reakcji SLA?",
        dokumenty=["SLA B2B: P0 15 min", "Regulamin płatności 14 dni"],
    )

    spany = eksporter.get_finished_spans()
    assert len(spany) == 3

    po_nazwie = {s.name: s for s in spany}
    root = po_nazwie["rag_request"]
    retrieval = po_nazwie["retrieval"]
    llm = po_nazwie["llm_generate"]

    # Wszystkie 3 spany muszą mieć ten sam trace_id, a dzieci wskazywać na root jako rodzica!
    assert root.context is not None
    assert retrieval.parent is not None and retrieval.parent.span_id == root.context.span_id
    assert llm.parent is not None and llm.parent.span_id == root.context.span_id
    assert format(root.context.trace_id, "032x") == wynik.trace_id

    # Weryfikacja atrybutów GenAI i wersji promptu
    assert (root.attributes or {})["prompt.version"] == "rag_v2@a1b2c3"
    assert (llm.attributes or {})["gen_ai.request.model"] == "claude-sonnet-4-6"
    assert float(str((llm.attributes or {})["gen_ai.cost_usd"])) == wynik.koszt_usd


def test_taksonomia_bledow_sortuje_najczestsze_awarie() -> None:
    awarie = [
        "brak_dokumentu_rag",
        "halucynacja_cytowania",
        "brak_dokumentu_rag",
        "brak_dokumentu_rag",
        "bledny_json",
    ]
    raport = podsumuj_taksonomie_bledow(awarie)
    assert raport[0] == ("brak_dokumentu_rag", 3, 60.0)
    assert raport[1][1] == 1
