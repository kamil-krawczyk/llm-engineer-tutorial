# plik: 02-caching-i-batch/caching_i_batch.py
"""Analizator stabilności Prompt Cache oraz generator i parser zadań Batch API (JSONL)."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

_WZORCE_ZABIAJACE_CACHE: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("znacznik_czasu_iso", re.compile(r"\b\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2})?\b")),
    (
        "uuid",
        re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I),
    ),
    ("id_sesji_lub_uzytkownika", re.compile(r"\b(?:user_id|session_id|request_id)\s*[:=]", re.I)),
)


@dataclass(frozen=True, slots=True)
class RaportStabilnosciCache:
    stabilny: bool
    szacowane_tokeny_prefiksu: int
    spelnia_prog_1024: bool
    wykryte_zagrozenia: list[str]


def sprawdz_prefiks_pod_prompt_cache(prefiks_systemowy: str) -> RaportStabilnosciCache:
    """Wykrywa wzorce unieważniające KV Cache (timestamp, UUID, user_id) w prefiksie."""
    zagrozenia: list[str] = []
    for nazwa, wzorzec in _WZORCE_ZABIAJACE_CACHE:
        if wzorzec.search(prefiks_systemowy):
            zagrozenia.append(nazwa)

    # Konserwatywna estymacja dla języka polskiego/kodu: ~3.5 znaku na token
    szacowane_tokeny = int(len(prefiks_systemowy) / 3.5)
    return RaportStabilnosciCache(
        stabilny=len(zagrozenia) == 0,
        szacowane_tokeny_prefiksu=szacowane_tokeny,
        spelnia_prog_1024=szacowane_tokeny >= 1024,
        wykryte_zagrozenia=zagrozenia,
    )


@dataclass(frozen=True, slots=True)
class PorownanieKosztowCache:
    koszt_bez_cache_usd: float
    koszt_z_cache_usd: float
    oszczednosc_usd: float
    oszczednosc_procent: float


def policz_ekonomie_prompt_cache(
    *,
    zapytania_dziennie: int,
    tokeny_prefiksu: int,
    tokeny_dynamiczne_wejscia: int,
    tokeny_wyjscia: int,
    wspolczynnik_trafien_cache: float,
    cena_wejscie_1m: float = 3.00,
    cena_cache_zapis_1m: float = 3.75,
    cena_cache_odczyt_1m: float = 0.30,
    cena_wyjscie_1m: float = 15.00,
) -> PorownanieKosztowCache:
    """Porównuje koszt miesięczny (30 dni) bez Prompt Caching vs z Prompt Caching."""
    if not 0.0 <= wspolczynnik_trafien_cache <= 1.0:
        raise ValueError("Współczynnik trafień cache musi mieścić się w [0.0, 1.0].")

    laczne_zapytania = zapytania_dziennie * 30
    wejscie_lacznie = tokeny_prefiksu + tokeny_dynamiczne_wejscia

    bez_cache = laczne_zapytania * (
        (wejscie_lacznie / 1_000_000) * cena_wejscie_1m
        + (tokeny_wyjscia / 1_000_000) * cena_wyjscie_1m
    )

    zapytania_hit = laczne_zapytania * wspolczynnik_trafien_cache
    zapytania_miss = laczne_zapytania * (1.0 - wspolczynnik_trafien_cache)

    z_cache = (
        zapytania_hit * (tokeny_prefiksu / 1_000_000) * cena_cache_odczyt_1m
        + zapytania_miss * (tokeny_prefiksu / 1_000_000) * cena_cache_zapis_1m
        + laczne_zapytania * (tokeny_dynamiczne_wejscia / 1_000_000) * cena_wejscie_1m
        + laczne_zapytania * (tokeny_wyjscia / 1_000_000) * cena_wyjscie_1m
    )

    oszczednosc = bez_cache - z_cache
    procent = (oszczednosc / bez_cache) * 100.0 if bez_cache > 0 else 0.0
    return PorownanieKosztowCache(
        koszt_bez_cache_usd=round(bez_cache, 2),
        koszt_z_cache_usd=round(z_cache, 2),
        oszczednosc_usd=round(oszczednosc, 2),
        oszczednosc_procent=round(procent, 1),
    )


class ZadanieBatch(BaseModel):
    model_config = ConfigDict(frozen=True)

    custom_id: str = Field(min_length=1, max_length=64)
    system_prompt: str = Field(min_length=1)
    user_prompt: str = Field(min_length=1)
    model: str = "gpt-4.1"
    max_tokens: int = Field(default=512, ge=1)


def zapisz_plik_batch_openai_jsonl(zadania: list[ZadanieBatch], sciezka: Path) -> int:
    """Generuje poprawny plik wejściowy JSONL dla OpenAI Batch API (50% taniej, 24h SLA)."""
    if not zadania:
        raise ValueError("Lista zadań Batch API nie może być pusta.")
    ids = [z.custom_id for z in zadania]
    if len(ids) != len(set(ids)):
        raise ValueError("Identyfikatory custom_id w pliku Batch API muszą być unikalne.")

    sciezka.parent.mkdir(parents=True, exist_ok=True)
    with sciezka.open("w", encoding="utf-8") as plik:
        for z in zadania:
            wiersz = {
                "custom_id": z.custom_id,
                "method": "POST",
                "url": "/v1/chat/completions",
                "body": {
                    "model": z.model,
                    "temperature": 0.0,
                    "max_tokens": z.max_tokens,
                    "messages": [
                        {"role": "system", "content": z.system_prompt},
                        {"role": "user", "content": z.user_prompt},
                    ],
                },
            }
            plik.write(json.dumps(wiersz, ensure_ascii=False) + "\n")
    return len(zadania)


def parsuj_wyniki_batch_jsonl(sciezka: Path) -> tuple[dict[str, str], dict[str, str]]:
    """Rozdziela wyjściowy plik JSONL Batch API na słownik sukcesów i słownik błędów."""
    sukcesy: dict[str, str] = {}
    bledy: dict[str, str] = {}
    with sciezka.open("r", encoding="utf-8") as plik:
        for linia in plik:
            oczyszczona = linia.strip()
            if not oczyszczona:
                continue
            rekord = json.loads(oczyszczona)
            cid = str(rekord["custom_id"])
            if rekord.get("error") is not None:
                bledy[cid] = str(rekord["error"])
                continue
            odp = rekord.get("response") or {}
            if odp.get("status_code") != 200:
                bledy[cid] = f"HTTP {odp.get('status_code')}"
                continue
            tresc = odp["body"]["choices"][0]["message"]["content"]
            sukcesy[cid] = str(tresc)
    return sukcesy, bledy


if __name__ == "__main__":
    raport = policz_ekonomie_prompt_cache(
        zapytania_dziennie=10_000,
        tokeny_prefiksu=8_000,
        tokeny_dynamiczne_wejscia=500,
        tokeny_wyjscia=400,
        wspolczynnik_trafien_cache=0.90,
    )
    print(f"Koszt miesięczny bez cache: ${raport.koszt_bez_cache_usd:,.2f}")
    print(f"Koszt miesięczny z cache:   ${raport.koszt_z_cache_usd:,.2f}")
    print(
        f"Oszczędność:                ${raport.oszczednosc_usd:,.2f} "
        f"({raport.oszczednosc_procent}%)"
    )
