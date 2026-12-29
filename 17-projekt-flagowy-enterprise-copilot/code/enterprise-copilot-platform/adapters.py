# plik: enterprise-copilot-platform/adapters.py
"""Adaptery DI (Protocol): hybrydowy RAG RBAC, wektorowy Semantic Cache, RouterLLM i HITL SQLite."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import httpx
import numpy as np
from numpy.typing import NDArray


@dataclass(frozen=True, slots=True)
class DokumentFirmowy:
    doc_id: str
    tenant_id: str
    allowed_roles: frozenset[str]
    tresc: str


def prosty_embedding_znakowy(tekst: str, wymiar: int = 512) -> NDArray[np.float32]:
    """Deterministyczny embedding n-gramowy (tryb CI $0; w trybie live: OpenAI/Voyage/Qdrant)."""
    wektor = np.zeros(wymiar, dtype=np.float32)
    znormalizowany = f" {tekst.lower().strip()} "
    if len(znormalizowany) < 3:
        return wektor
    for i in range(len(znormalizowany) - 2):
        trigram = znormalizowany[i : i + 3].encode("utf-8")
        indeks = int(hashlib.blake2b(trigram, digest_size=2).hexdigest(), 16) % wymiar
        wektor[indeks] += 1.0
    norma = float(np.linalg.norm(wektor))
    return wektor / norma if norma > 0.0 else wektor


class RetrieverRBAC(Protocol):
    def szukaj(
        self, tenant_id: str, role: frozenset[str], pytanie: str, *, limit: int = 3
    ) -> list[DokumentFirmowy]: ...


class LokalnyRetrieverHybrydowy:
    """Hybrydowe wyszukiwanie (BM25-like + kosinus + RRF) z twardym pre-filteringiem RBAC/ACL."""

    def __init__(self, dokumenty: Sequence[DokumentFirmowy]) -> None:
        self._dokumenty = list(dokumenty)
        self._wektory = {d.doc_id: prosty_embedding_znakowy(d.tresc) for d in self._dokumenty}

    def szukaj(
        self, tenant_id: str, role: frozenset[str], pytanie: str, *, limit: int = 3
    ) -> list[DokumentFirmowy]:
        kandydaci = [
            d
            for d in self._dokumenty
            if d.tenant_id == tenant_id and bool(d.allowed_roles & role)
        ]
        if not kandydaci:
            return []

        slowa = {s.lower().strip("?.,!:") for s in pytanie.split() if len(s) >= 3}
        q_vec = prosty_embedding_znakowy(pytanie)

        leksykalne: list[tuple[int, DokumentFirmowy]] = []
        semantyczne: list[tuple[float, DokumentFirmowy]] = []
        for dok in kandydaci:
            tresc_low = dok.tresc.lower()
            trafienia = sum(1 for s in slowa if s in tresc_low)
            sim = float(np.dot(q_vec, self._wektory[dok.doc_id]))
            if trafienia > 0:
                leksykalne.append((trafienia, dok))
            if sim >= 0.50:
                semantyczne.append((sim, dok))

        if not leksykalne and not semantyczne:
            return []

        leksykalne.sort(key=lambda x: x[0], reverse=True)
        semantyczne.sort(key=lambda x: x[0], reverse=True)

        # Reciprocal Rank Fusion (k=60)
        wyniki_rrf: dict[str, float] = {}
        mapa_dok = {d.doc_id: d for d in kandydaci}
        for rank, (_, dok) in enumerate(leksykalne, start=1):
            wyniki_rrf[dok.doc_id] = wyniki_rrf.get(dok.doc_id, 0.0) + 1.0 / (60 + rank)
        for rank, (_, dok) in enumerate(semantyczne, start=1):
            wyniki_rrf[dok.doc_id] = wyniki_rrf.get(dok.doc_id, 0.0) + 1.0 / (60 + rank)

        posortowane_ids = sorted(wyniki_rrf, key=lambda did: wyniki_rrf[did], reverse=True)
        return [mapa_dok[did] for did in posortowane_ids[:limit]]


class SemanticCacheStore(Protocol):
    def pobierz(
        self, tenant_id: str, role: frozenset[str], pytanie: str
    ) -> tuple[str, list[str]] | None: ...

    def zapisz(
        self,
        tenant_id: str,
        role: frozenset[str],
        pytanie: str,
        odpowiedz: str,
        cytowania: list[str],
    ) -> None: ...


class WektorowySemanticCache:
    """Semantyczny cache wektorowy (kosinus >= próg) izolowany twardo per (tenant_id, role)."""

    def __init__(self, *, prog_podobienstwa: float = 0.88) -> None:
        self._prog = prog_podobienstwa
        self._wpisy: dict[
            tuple[str, frozenset[str]],
            list[tuple[NDArray[np.float32], str, list[str]]],
        ] = {}

    def pobierz(
        self, tenant_id: str, role: frozenset[str], pytanie: str
    ) -> tuple[str, list[str]] | None:
        wiadro = self._wpisy.get((tenant_id, role))
        if not wiadro:
            return None
        q_vec = prosty_embedding_znakowy(pytanie)
        najlepszy_sim = -1.0
        najlepszy_wynik: tuple[str, list[str]] | None = None
        for vec, odp, cyt in wiadro:
            sim = float(np.dot(q_vec, vec))
            if sim > najlepszy_sim:
                najlepszy_sim = sim
                najlepszy_wynik = (odp, list(cyt))
        if najlepszy_sim >= self._prog:
            return najlepszy_wynik
        return None

    def zapisz(
        self,
        tenant_id: str,
        role: frozenset[str],
        pytanie: str,
        odpowiedz: str,
        cytowania: list[str],
    ) -> None:
        klucz = (tenant_id, role)
        self._wpisy.setdefault(klucz, []).append(
            (prosty_embedding_znakowy(pytanie), odpowiedz, list(cytowania))
        )


class MagazynHITL(Protocol):
    def utworz_zgode(self, approval_id: str, tenant_id: str, kwota_pln: float) -> None: ...
    def zatwierdz(self, approval_id: str) -> bool: ...
    def pobierz_status(self, approval_id: str) -> str | None: ...


class TrwalyMagazynHITLSQLite:
    """Trwały rejestr decyzji Human-in-the-Loop w SQLite (przeżywa restart, zgodny z ZDR)."""

    def __init__(self, sciezka_db: Path | str = ":memory:") -> None:
        self._conn = sqlite3.connect(str(sciezka_db), check_same_thread=False)
        self._conn.execute(
            "CREATE TABLE IF NOT EXISTS zgody_hitl ("
            "approval_id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, "
            "kwota_pln REAL NOT NULL, status TEXT NOT NULL)"
        )
        self._conn.commit()

    def utworz_zgode(self, approval_id: str, tenant_id: str, kwota_pln: float) -> None:
        self._conn.execute(
            "INSERT INTO zgody_hitl (approval_id, tenant_id, kwota_pln, status) "
            "VALUES (?, ?, ?, 'pending')",
            (approval_id, tenant_id, kwota_pln),
        )
        self._conn.commit()

    def zatwierdz(self, approval_id: str) -> bool:
        kursor = self._conn.execute(
            "UPDATE zgody_hitl SET status = 'approved' "
            "WHERE approval_id = ? AND status = 'pending'",
            (approval_id,),
        )
        self._conn.commit()
        return kursor.rowcount == 1

    def pobierz_status(self, approval_id: str) -> str | None:
        wiersz = self._conn.execute(
            "SELECT status FROM zgody_hitl WHERE approval_id = ?", (approval_id,)
        ).fetchone()
        return str(wiersz[0]) if wiersz is not None else None


@dataclass(frozen=True, slots=True)
class OdpowiedzSilnikaLLM:
    dostawca: str
    tekst: str
    koszt_usd: float


class RouterLLMProtocol(Protocol):
    def ustaw_awarie_dostawcy(self, dostawca: str, awaria: bool) -> None: ...

    async def generuj(
        self, pytanie: str, dokumenty: list[DokumentFirmowy]
    ) -> OdpowiedzSilnikaLLM: ...

    def strumieniuj(
        self, pytanie: str, dokumenty: list[DokumentFirmowy]
    ) -> AsyncIterator[tuple[str, str]]: ...


class RouterLLMLokalny:
    """Deterministyczny async router (tryb test/CI $0) z fallbackiem i strumieniowaniem tokenów."""

    def __init__(self, dostawcy: Sequence[str] = ("anthropic", "openai", "gemini")) -> None:
        self._dostawcy = list(dostawcy)
        self._awaryjni: set[str] = set()

    def ustaw_awarie_dostawcy(self, dostawca: str, awaria: bool) -> None:
        if awaria:
            self._awaryjni.add(dostawca)
        else:
            self._awaryjni.discard(dostawca)

    def _wybierz_aktywnego(self) -> str:
        for d in self._dostawcy:
            if d not in self._awaryjni:
                return d
        raise RuntimeError("Brak dostępnych dostawców LLM (wszyscy w stanie awarii).")

    def _zbuduj_tresc(self, pytanie: str, dokumenty: list[DokumentFirmowy]) -> str:
        if not dokumenty:
            return "Brak informacji w dostępnych źródłach dla twoich uprawnień."
        cytowania = [d.doc_id for d in dokumenty]
        return f"Na podstawie źródeł {cytowania}: {dokumenty[0].tresc} (pytanie: {pytanie})"

    async def generuj(
        self, pytanie: str, dokumenty: list[DokumentFirmowy]
    ) -> OdpowiedzSilnikaLLM:
        dostawca = self._wybierz_aktywnego()
        return OdpowiedzSilnikaLLM(
            dostawca=dostawca,
            tekst=self._zbuduj_tresc(pytanie, dokumenty),
            koszt_usd=0.0018,
        )

    async def strumieniuj(
        self, pytanie: str, dokumenty: list[DokumentFirmowy]
    ) -> AsyncIterator[tuple[str, str]]:
        dostawca = self._wybierz_aktywnego()
        tresc = self._zbuduj_tresc(pytanie, dokumenty)
        for slowo in tresc.split():
            yield dostawca, slowo + " "


class AdapterLiveAIGateway:
    """Produkcyjny adapter async HTTP do AI Gateway (LiteLLM / OpenAI / vLLM) dla Fazy 2."""

    def __init__(self, base_url: str, api_key: str, model: str = "frontier-primary") -> None:
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._model = model
        self._awaria = False

    def ustaw_awarie_dostawcy(self, dostawca: str, awaria: bool) -> None:
        if dostawca == self._model:
            self._awaria = awaria

    async def generuj(
        self, pytanie: str, dokumenty: list[DokumentFirmowy]
    ) -> OdpowiedzSilnikaLLM:
        if self._awaria:
            raise RuntimeError("Brama AI Gateway oznaczona jako awaryjna.")
        kontekst = "\n".join(f"[{d.doc_id}] {d.tresc}" for d in dokumenty) or "BRAK_DANYCH"
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                f"{self._base_url}/chat/completions",
                headers={"Authorization": f"Bearer {self._api_key}"},
                json={
                    "model": self._model,
                    "messages": [
                        {
                            "role": "system",
                            "content": "Odpowiadaj wyłącznie na podstawie źródeł i cytuj [DOC-ID].",
                        },
                        {"role": "user", "content": f"Źródła:\n{kontekst}\n\nPytanie: {pytanie}"},
                    ],
                },
            )
            resp.raise_for_status()
            dane = resp.json()
        tekst = str(dane["choices"][0]["message"]["content"])
        return OdpowiedzSilnikaLLM(dostawca=f"gateway:{self._model}", tekst=tekst, koszt_usd=0.002)

    async def strumieniuj(
        self, pytanie: str, dokumenty: list[DokumentFirmowy]
    ) -> AsyncIterator[tuple[str, str]]:
        kontekst = "\n".join(f"[{d.doc_id}] {d.tresc}" for d in dokumenty) or "BRAK_DANYCH"
        async with (
            httpx.AsyncClient(timeout=60.0) as client,
            client.stream(
                "POST",
                f"{self._base_url}/chat/completions",
                headers={"Authorization": f"Bearer {self._api_key}"},
                json={
                    "model": self._model,
                    "stream": True,
                    "messages": [
                        {"role": "system", "content": "Odpowiadaj wyłącznie ze źródeł."},
                        {"role": "user", "content": f"Źródła:\n{kontekst}\n\nPytanie: {pytanie}"},
                    ],
                },
            ) as resp,
        ):
            resp.raise_for_status()
            async for linia in resp.aiter_lines():
                if not linia.startswith("data: "):
                    continue
                payload = linia.removeprefix("data: ").strip()
                if payload == "[DONE]":
                    break
                fragment = json.loads(payload)["choices"][0]["delta"].get("content", "")
                if fragment:
                    yield f"gateway:{self._model}", str(fragment)
