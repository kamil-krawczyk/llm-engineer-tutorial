# plik: 01-rbac-i-cytowania/test_rbac_i_cytowania.py
"""Testy bezpieczeństwa izolacji RBAC/ACL, przewagi pre-filteringu oraz weryfikacji cytowań."""

from __future__ import annotations

from qdrant_client import QdrantClient

from rbac_i_cytowania import (
    FRAZA_BRAKU_DANYCH,
    BezpiecznyIndeksRBAC,
    DokumentACL,
    KontekstUzytkownika,
    ZrodloCytowane,
    zweryfikuj_cytowania,
)


def _zbuduj_indeks_firmowy() -> BezpiecznyIndeksRBAC:
    indeks = BezpiecznyIndeksRBAC(QdrantClient(":memory:"), kolekcja="docs_enterprise", wymiar=3)
    # 3 tajne dokumenty zarządu są najbliżej zapytania [1.0, 0.0, 0.0]
    for i in range(1, 4):
        indeks.dodaj_dokument(
            DokumentACL(
                doc_id=f"zarzad-place-{i}",
                tenant_id="acme",
                dozwolone_role=["hr_director", "board"],
                tresc=f"Poufna lista płac zarządu #{i}: premia 40%.",
                wektor=[0.99 - i * 0.01, 0.05, 0.0],
            )
        )
    # Dokument publiczny dla pracownika jest nieco dalej wektorowo (pozycja 4 globalnie)
    indeks.dodaj_dokument(
        DokumentACL(
            doc_id="public-urlopy",
            tenant_id="acme",
            dozwolone_role=["employee", "hr_director"],
            tresc="Pracownik ma prawo do 26 dni urlopu rocznie.",
            wektor=[0.85, 0.25, 0.0],
        )
    )
    # Dokument zupełnie innego najemcy (konkurencja!) z rolą employee
    indeks.dodaj_dokument(
        DokumentACL(
            doc_id="beta-sekret",
            tenant_id="beta_corp",
            dozwolone_role=["employee"],
            tresc="Poufna strategia firmy Beta Corp.",
            wektor=[1.0, 0.0, 0.0],
        )
    )
    return indeks


def test_prefiltering_chroni_przed_wyciekiem_i_zwraca_dozwolony_dokument() -> None:
    indeks = _zbuduj_indeks_firmowy()
    pracownik = KontekstUzytkownika(user_id="u1", tenant_id="acme", role=frozenset({"employee"}))

    # Post-filtering bierze Top-3 globalnie (beta-sekret + 2 dokumenty zarządu) i zwraca 0 wyników!
    wynik_post = indeks.szukaj_naiwnie_postfiltering([1.0, 0.0, 0.0], pracownik, limit=3)
    assert wynik_post == []

    # Pre-filtering filtruje w indeksie PRZED Top-3 -> zero wycieków + znajduje public-urlopy!
    wynik_pre = indeks.szukaj_bezpiecznie([1.0, 0.0, 0.0], pracownik, limit=3)
    assert [z.doc_id for z in wynik_pre] == ["public-urlopy"]


def test_nieuprawniony_uzytkownik_dostaje_dokladnie_zero_wynikow() -> None:
    indeks = _zbuduj_indeks_firmowy()
    stazysta_zewnetrzny = KontekstUzytkownika(
        user_id="u_ext", tenant_id="gamma_corp", role=frozenset({"employee", "board"})
    )
    wynik = indeks.szukaj_bezpiecznie([1.0, 0.0, 0.0], stazysta_zewnetrzny, limit=5)
    assert wynik == []


def test_weryfikator_cytowan_lapie_halucynacje_i_zmyslone_indeksy() -> None:
    zrodla = [ZrodloCytowane(indeks=1, doc_id="public-urlopy", tresc="26 dni urlopu.")]

    ok = zweryfikuj_cytowania("Przysługuje Ci 26 dni urlopu [1].", zrodla)
    assert ok.poprawna is True
    assert ok.uzyte_indeksy == [1]

    zmyslone = zweryfikuj_cytowania("Premia wynosi 40% [2].", zrodla)
    assert zmyslone.poprawna is False
    assert zmyslone.nieistniejace_indeksy == [2]

    brak_cytowania = zweryfikuj_cytowania("Przysługuje Ci 26 dni urlopu.", zrodla)
    assert brak_cytowania.poprawna is False

    # Brak źródeł -> akceptujemy wyłącznie jawną odmowę, nigdy halucynację
    assert zweryfikuj_cytowania(FRAZA_BRAKU_DANYCH, []).poprawna is True
    assert zweryfikuj_cytowania("Zgaduję, że premia to 10%.", []).poprawna is False
