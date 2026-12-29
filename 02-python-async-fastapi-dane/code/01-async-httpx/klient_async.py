# plik: 01-async-httpx/klient_async.py
"""Odporny asynchroniczny klient HTTP pod API LLM: Semaphore, TaskGroup, tenacity, streaming."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass

import httpx
from tenacity import (
    AsyncRetrying,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential_jitter,
)


class BladPrzejsciowyAPI(RuntimeError):
    """Błąd 429 lub 5xx, który wolno i należy ponowić z backoffem."""


class BladTrwalyAPI(RuntimeError):
    """Błąd 4xx (np. 400, 401, 403), którego NIE wolno ponawiać."""


@dataclass(frozen=True, slots=True)
class OdpowiedzUpstream:
    indeks: int
    tekst: str


def _czy_blad_do_ponowienia(exc: BaseException) -> bool:
    return isinstance(exc, (BladPrzejsciowyAPI, httpx.TimeoutException, httpx.NetworkError))


class OdpornyKlientLLM:
    """Klient HTTP z pulą połączeń, semaforem współbieżności i retry tylko na 429/5xx."""

    def __init__(
        self,
        base_url: str,
        *,
        max_rownoleglych: int = 5,
        timeout_s: float = 10.0,
        max_prob: int = 3,
        bazowe_opoznienie_s: float = 0.05,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._semafor = asyncio.Semaphore(max_rownoleglych)
        self._max_prob = max_prob
        self._bazowe_opoznienie_s = bazowe_opoznienie_s
        self._client = httpx.AsyncClient(
            base_url=base_url,
            timeout=httpx.Timeout(timeout_s),
            limits=httpx.Limits(
                max_connections=max_rownoleglych * 2,
                max_keepalive_connections=max_rownoleglych,
            ),
            transport=transport,
        )

    async def __aenter__(self) -> OdpornyKlientLLM:
        return self

    async def __aexit__(self, *args: object) -> None:
        await self._client.aclose()

    async def _wywolaj_raz(self, prompt: str) -> str:
        odp = await self._client.post("/v1/complete", json={"prompt": prompt})
        if odp.status_code == 429 or 500 <= odp.status_code < 600:
            raise BladPrzejsciowyAPI(f"Przejściowy błąd upstreamu: HTTP {odp.status_code}")
        if 400 <= odp.status_code < 500:
            raise BladTrwalyAPI(f"Trwały błąd żądania: HTTP {odp.status_code} ({odp.text})")
        dane = odp.json()
        return str(dane["text"])

    async def zapytaj(self, prompt: str) -> str:
        """Wysyła jedno żądanie z limitem semafora i wykładniczym backoffem + jitterem."""
        async with self._semafor:
            async for proba in AsyncRetrying(
                retry=retry_if_exception(_czy_blad_do_ponowienia),
                stop=stop_after_attempt(self._max_prob),
                wait=wait_exponential_jitter(multiplier=self._bazowe_opoznienie_s, max=1.0),
                reraise=True,
            ):
                with proba:
                    return await self._wywolaj_raz(prompt)
        raise AssertionError("Nieosiągalne")

    async def zapytaj_wszystkie(self, prompty: list[str]) -> list[OdpowiedzUpstream]:
        """Uruchamia partię zapytań współbieżnie w `asyncio.TaskGroup` z zachowaniem kolejności."""
        wyniki: list[OdpowiedzUpstream | None] = [None] * len(prompty)

        async def _zadanie(idx: int, tekst_promptu: str) -> None:
            odp = await self.zapytaj(tekst_promptu)
            wyniki[idx] = OdpowiedzUpstream(indeks=idx, tekst=odp)

        async with asyncio.TaskGroup() as grupa:
            for i, p in enumerate(prompty):
                grupa.create_task(_zadanie(i, p))

        return [w for w in wyniki if w is not None]

    async def strumieniuj_linie(self, prompt: str) -> AsyncIterator[str]:
        """Strumieniuje odpowiedź linia po linii bez buforowania całego ciała w pamięci."""
        async with (
            self._semafor,
            self._client.stream("POST", "/v1/stream", json={"prompt": prompt}) as odp,
        ):
            if odp.status_code >= 400:
                raise BladTrwalyAPI(f"Błąd strumienia: HTTP {odp.status_code}")
            async for linia in odp.aiter_lines():
                if linia.startswith("data: "):
                    fragment = linia[6:]
                    if fragment == "[DONE]":
                        return
                    yield fragment


def ciezkie_obliczenie_cpu(n: int) -> int:
    """Synchroniczna funkcja CPU-bound, którą należy delegować przez `asyncio.to_thread`."""
    suma = 0
    for i in range(n):
        suma += (i * i) % 97
    return suma


async def policz_cpu_bez_blokowania_petli(n: int) -> int:
    """Przenosi zadanie CPU do puli wątków, aby nie zamrozić pętli zdarzeń."""
    return await asyncio.to_thread(ciezkie_obliczenie_cpu, n)
