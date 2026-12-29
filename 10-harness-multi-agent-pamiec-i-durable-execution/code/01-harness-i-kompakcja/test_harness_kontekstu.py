# plik: 01-harness-i-kompakcja/test_harness_kontekstu.py
"""Testy Harness Engineeringu: offloading, kompakcja kontekstu i progressive disclosure."""

from __future__ import annotations

from pathlib import Path

from harness_kontekstu import (
    DefinicjaNarzedziaSkrocona,
    RejestrProgressiveDisclosure,
    ZdarzeniePetli,
    kompaktuj_historie_agenta,
    szacuj_tokeny,
    zrzuc_duzy_wynik_narzedzia,
)


def test_offloading_zapisuje_duzy_log_do_pliku_i_chroni_kontekst(tmp_path: Path) -> None:
    ogromny_log = "2026-12-30 ERROR timeout\n" * 200  # ~5000 znaków
    wynik = zrzuc_duzy_wynik_narzedzia(
        ogromny_log,
        tmp_path / "artefakty",
        nazwa_narzedzia="pobierz_logi",
        max_znakow_inline=400,
    )
    assert "[OFFLOADED_ARTIFACT" in wynik
    assert len(wynik) < 500
    pliki = list((tmp_path / "artefakty").glob("pobierz_logi_*.txt"))
    assert len(pliki) == 1
    assert pliki[0].read_text(encoding="utf-8") == ogromny_log


def test_kompakcja_zmniejsza_zuzycie_tokenow_i_zachowuje_swieze_kroki() -> None:
    historia = [
        ZdarzeniePetli("user", "Zdiagnozuj błąd 504 w usłudze płatności."),
        ZdarzeniePetli("tool", "Krok 1: " + ("szczegóły logów " * 40), narzedzie="grep"),
        ZdarzeniePetli("tool", "Krok 2: " + ("konfiguracja proxy " * 40), narzedzie="read_file"),
        ZdarzeniePetli("assistant", "Znalazłem timeout 5s w nginx."),
        ZdarzeniePetli("tool", "pytest: 12 passed", narzedzie="run_tests"),
    ]
    przed = sum(szacuj_tokeny(z.tresc) for z in historia)
    po_kompakcji, wykonano = kompaktuj_historie_agenta(
        historia,
        limit_tokenow=200,
        zachowaj_ostatnie=2,
    )
    po = sum(szacuj_tokeny(z.tresc) for z in po_kompakcji)

    assert wykonano is True
    assert po < przed
    assert po_kompakcji[0].rola == "compaction_summary"
    assert po_kompakcji[-1].tresc == "pytest: 12 passed"
    assert po_kompakcji[-2].tresc == "Znalazłem timeout 5s w nginx."


def test_progressive_disclosure_laduje_tylko_potrzebne_schematy() -> None:
    rejestr = RejestrProgressiveDisclosure(
        [
            DefinicjaNarzedziaSkrocona(
                "sql_query", "dane", "Zapytanie SQL", '{"name":"sql_query"}'
            ),
            DefinicjaNarzedziaSkrocona("git_diff", "kod", "Diff w repo", '{"name":"git_diff"}'),
            DefinicjaNarzedziaSkrocona("jira_create", "ops", "Nowy ticket", '{"name":"jira"}'),
        ]
    )
    schematy = rejestr.zaladuj_schematy_dla_grup({"kod"})
    assert schematy == ['{"name":"git_diff"}']
    assert set(rejestr.pobierz_katalog_grup()) == {"dane", "kod", "ops"}
