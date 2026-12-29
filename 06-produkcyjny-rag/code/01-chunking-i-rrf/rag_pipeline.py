# plik: 01-chunking-i-rrf/rag_pipeline.py
"""Hierarchiczny chunking (parent-child), Contextual Retrieval, BM25 i Reciprocal Rank Fusion."""

from __future__ import annotations

import hashlib
import math
import re
from collections import Counter
from dataclasses import dataclass

import numpy as np
import numpy.typing as npt

_TOKEN_RE = re.compile(r"[a-z0-9ąćęłńóśźż_/-]+", re.IGNORECASE)


def tokenizuj_leksykalnie(tekst: str) -> list[str]:
    """Tokenizator zachowujący kody błędów i symbole (np. `ERR_409_LOCK`, `FV/2026/09`)."""
    return [t.lower() for t in _TOKEN_RE.findall(tekst)]


@dataclass(frozen=True, slots=True)
class ChunkDziecko:
    """Mały fragment indeksowany wektorowo i leksykalnie (wskazuje na szerszy blok rodzica)."""

    chunk_id: str
    parent_id: str
    sciezka_sekcji: str
    tresc_surowa: str
    tresc_kontekstowa: str


@dataclass(frozen=True, slots=True)
class WynikParentChild:
    rodzice: dict[str, str]
    dzieci: list[ChunkDziecko]


def podziel_markdown_parent_child(
    dokument_md: str,
    *,
    tytul_dokumentu: str,
    max_znakow_dziecka: int = 240,
) -> WynikParentChild:
    """Dzieli ustrukturyzowany Markdown (np. wyjście z Docling) na bloki parent-child.

    Tabele Markdown (`| ... |`) nigdy nie są rozcinane w połowie wiersza ani oddzielane od
    swojego nagłówka sekcji. Do każdego dziecka dopisywany jest prefiks Contextual Retrieval.
    """
    rodzice: dict[str, str] = {}
    dzieci: list[ChunkDziecko] = []

    biezacy_h1 = tytul_dokumentu
    biezacy_h2 = "Wstęp"
    bufor_sekcji: list[str] = []

    def zamknij_sekcje() -> None:
        if not bufor_sekcji:
            return
        pelna_sekcja = "\n".join(bufor_sekcji).strip()
        if not pelna_sekcja:
            return
        sciezka = f"{biezacy_h1} > {biezacy_h2}"
        parent_id = hashlib.sha256(f"{sciezka}:{pelna_sekcja}".encode()).hexdigest()[:12]
        rodzice[parent_id] = f"[{sciezka}]\n{pelna_sekcja}"

        # Podział sekcji na mniejsze dzieci po akapitach (z zachowaniem pełnych tabel)
        akapity = [a.strip() for a in pelna_sekcja.split("\n\n") if a.strip()]
        biezacy_kawalek: list[str] = []
        biezaca_dlugosc = 0

        def zapisz_dziecko(tekst: str, idx: int) -> None:
            kontekst = (
                f"Dokument: {tytul_dokumentu} | Sekcja: {sciezka}. "
                f"Fragment dotyczy: {biezacy_h2}.\n{tekst}"
            )
            dzieci.append(
                ChunkDziecko(
                    chunk_id=f"{parent_id}_{idx}",
                    parent_id=parent_id,
                    sciezka_sekcji=sciezka,
                    tresc_surowa=tekst,
                    tresc_kontekstowa=kontekst,
                )
            )

        nr_dziecka = 0
        for akapit in akapity:
            czy_tabela = akapit.startswith("|")
            if czy_tabela:
                if biezacy_kawalek:
                    zapisz_dziecko("\n\n".join(biezacy_kawalek), nr_dziecka)
                    nr_dziecka += 1
                    biezacy_kawalek = []
                    biezaca_dlugosc = 0
                zapisz_dziecko(akapit, nr_dziecka)
                nr_dziecka += 1
                continue

            if biezacy_kawalek and biezaca_dlugosc + len(akapit) > max_znakow_dziecka:
                zapisz_dziecko("\n\n".join(biezacy_kawalek), nr_dziecka)
                nr_dziecka += 1
                biezacy_kawalek = []
                biezaca_dlugosc = 0

            biezacy_kawalek.append(akapit)
            biezaca_dlugosc += len(akapit)

        if biezacy_kawalek:
            zapisz_dziecko("\n\n".join(biezacy_kawalek), nr_dziecka)

    for linia in dokument_md.splitlines():
        if linia.startswith("# "):
            zamknij_sekcje()
            bufor_sekcji = []
            biezacy_h1 = linia[2:].strip()
            biezacy_h2 = "Ogólne"
        elif linia.startswith("## "):
            zamknij_sekcje()
            bufor_sekcji = []
            biezacy_h2 = linia[3:].strip()
        else:
            bufor_sekcji.append(linia)

    zamknij_sekcje()
    return WynikParentChild(rodzice=rodzice, dzieci=dzieci)


class IndeksBM25:
    """Ręczna implementacja BM25 (Okapi) bez zewnętrznych zależności."""

    def __init__(self, dokumenty: dict[str, str], *, k1: float = 1.5, b: float = 0.75) -> None:
        self._k1 = k1
        self._b = b
        self._ids = list(dokumenty.keys())
        self._tf: list[Counter[str]] = []
        self._dlugosci: list[int] = []
        df: Counter[str] = Counter()

        for doc_id in self._ids:
            tokeny = tokenizuj_leksykalnie(dokumenty[doc_id])
            licznik = Counter(tokeny)
            self._tf.append(licznik)
            self._dlugosci.append(len(tokeny))
            for slowo in licznik:
                df[slowo] += 1

        self._n = len(self._ids)
        self._avgdl = sum(self._dlugosci) / max(self._n, 1)
        self._idf: dict[str, float] = {
            slowo: math.log(1.0 + (self._n - freq + 0.5) / (freq + 0.5))
            for slowo, freq in df.items()
        }

    def szukaj(self, zapytanie: str, top_k: int = 5) -> list[tuple[str, float]]:
        tokeny_q = tokenizuj_leksykalnie(zapytanie)
        wyniki: list[tuple[str, float]] = []
        for idx, doc_id in enumerate(self._ids):
            score = 0.0
            dl = self._dlugosci[idx]
            tf_doc = self._tf[idx]
            for term in tokeny_q:
                if term not in tf_doc:
                    continue
                freq = tf_doc[term]
                idf = self._idf.get(term, 0.0)
                licznik = freq * (self._k1 + 1.0)
                mianownik = freq + self._k1 * (1.0 - self._b + self._b * (dl / max(self._avgdl, 1)))
                score += idf * (licznik / mianownik)
            if score > 0.0:
                wyniki.append((doc_id, score))
        wyniki.sort(key=lambda x: x[1], reverse=True)
        return wyniki[:top_k]


def reciprocal_rank_fusion(
    listy_rankingowe: list[list[str]],
    *,
    k: int = 60,
) -> list[tuple[str, float]]:
    """Łączy wiele list rankingowych (np. Dense + BM25) wzorem RRF: sum(1 / (k + rank))."""
    if k <= 0:
        raise ValueError("Stała wygładzania RRF `k` musi być dodatnia.")
    wyniki: dict[str, float] = {}
    for lista in listy_rankingowe:
        for pozycja, doc_id in enumerate(lista, start=1):
            wyniki[doc_id] = wyniki.get(doc_id, 0.0) + 1.0 / (k + pozycja)
    return sorted(wyniki.items(), key=lambda x: x[1], reverse=True)


def szukaj_gesto_numpy(
    zapytanie_vec: npt.NDArray[np.float32],
    dokumenty_vecs: dict[str, npt.NDArray[np.float32]],
    top_k: int = 5,
) -> list[str]:
    """Proste wyszukiwanie gęste (cosine similarity) zwracające posortowane ID dokumentów."""
    ids = list(dokumenty_vecs.keys())
    macierz = np.stack([dokumenty_vecs[i] for i in ids]).astype(np.float32)
    normy = np.linalg.norm(macierz, axis=1)
    norma_q = float(np.linalg.norm(zapytanie_vec))
    scores = (macierz @ zapytanie_vec) / (np.where(normy == 0.0, 1.0, normy) * max(norma_q, 1e-8))
    kolejnosc = np.argsort(scores)[::-1][:top_k]
    return [ids[int(i)] for i in kolejnosc]
