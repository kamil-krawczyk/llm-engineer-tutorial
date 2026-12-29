---
id: llm-eng-02-01
title: GIL, asyncio, odporny klient httpx, tenacity i testy respx
difficulty: Średni
section: Część I — Wbudowany kurs: Produkcyjny Python dla AI / LLM Engineera
prerequisites:
  - ../01-python-podstawy-i-pydantic/03-pydantic-v2-i-pytest.md
---

# 1. GIL, `asyncio`, odporny klient `httpx`, `tenacity` i testy `respx`

## Informacje o module

- **Poziom trudności:** Średni (dla programisty znającego współbieżność z Go lub `Future`/`async` z Darta).
- **Wymagania wstępne:** [Moduł 1](../01-python-podstawy-i-pydantic/README.md) (`Protocol`, dekoratory, `Pydantic v2`, `pytest`). Nie musisz znać wcześniejszych wersji `asyncio` z Pythona 3.7–3.10 ani biblioteki `requests`.
- **Cele nauki:** Po tej lekcji potrafisz:
  1. Wyjaśnić prawdziwy model współbieżności CPythona: czym jest GIL (*Global Interpreter Lock*), czym `asyncio` różni się od goroutines w Go i dlaczego jedno synchroniczne `time.sleep` lub `requests.post` zamraża cały serwer `FastAPI`.
  2. Zbudować produkcyjny, asynchroniczny klient HTTP (`httpx.AsyncClient`) z pulą połączeń, ograniczeniem równoległości (`asyncio.Semaphore`), grupowaniem zadań (`asyncio.TaskGroup`) i strumieniowaniem `aiter_lines()`.
  3. Zastosować inteligentne ponawianie z wykładniczym backoffem i jitterem (`tenacity`) **wyłącznie** dla błędów przejściowych (`429`, `5xx`, timeouty), nigdy dla trwałych błędów `400`/`401`, oraz oddelegować blokujące obliczenia CPU przez `asyncio.to_thread`.
  4. Przetestować wszystkie scenariusze sieciowe deterministycznie bez dotykania internetu za pomocą `pytest-asyncio` i `respx`.

---

Aplikacja LLM spędza **95–99% czasu swojego życia na czekaniu na sieć**: na odpowiedź z API OpenAI, Anthropic lub Google Gemini, na zapytanie do Postgresa z `pgvector`, na odczyt z Qdranta albo wywołanie narzędzia MCP. Jeśli w serwerze webowym obsłużysz te połączenia synchronicznie (jeden wątek na żądanie z blokującym `requests.post`), to przy 50 równoległych użytkownikach i 12-sekundowej odpowiedzi modelu rozumującego potrzebujesz 50 ciężkich wątków systemowych, a przy 500 użytkownikach serwer albo kończy pamięć, albo odrzuca połączenia.

Programista Go odruchowo sięga wtedy po lekkie goroutines i zakłada, że środowisko uruchomieniowe samo rozłoży je po wszystkich rdzeniach procesora i wywłaszczy w dowolnym momencie. W Pythonie takie założenie prowadzi do katastrofalnych awarii wydajnościowych. Żeby pisać szybkie i odporne serwisy AI w Pythonie, musisz dokładnie rozumieć dwa mechanizmy: **GIL** oraz **jednowątkową, kooperacyjną pętlę zdarzeń `asyncio`**.

## 1. GIL i pętla zdarzeń `asyncio` kontra goroutines w Go

W standardowym interpreterze CPython 3.12 istnieje **GIL** (ang. *Global Interpreter Lock*) — jeden globalny muteks chroniący wewnętrzne struktury zarządzania pamięcią (zwłaszcza liczniki referencji `ob_refcnt` obiektów `PyObject`). Skutek jest prosty: w ramach jednego procesu Pythona **tylko jeden wątek OS naraz wykonuje bajtkod Pythona**, nawet jeśli serwer ma 16 rdzeni CPU. W Go harmonogram *M:N* jednocześnie wykonuje tysiące goroutines na wszystkich rdzeniach i wywłaszcza je automatycznie co ok. 10 ms.

Dlaczego więc Python w ogóle nadaje się do wysokowydajnych systemów AI? Z dwóch powodów:
1. **Operacje I/O (sieć, dysk) oraz rozszerzenia C/Rust (`numpy`, `pydantic-core`, OpenSSL) zwalniają GIL.** Gdy wątek czeka na bajty z gniazda TCP z OpenAI albo mnoży macierze w `numpy`, GIL jest oddany.
2. **`asyncio` w ogóle nie potrzebuje wielu wątków do tysięcy połączeń sieciowych.** Działa dokładnie tak samo jak pętla zdarzeń w Darcie (*Isolate event loop*) lub Node.js: jeden wątek systemu operacyjnego obsługuje kolejkę lekkich współprogramów (*coroutines*, koszt ok. 2–4 KiB pamięci na zadanie zamiast ~1–8 MiB stosu wątku OS) i używa mechanizmu jądra systemu (`kqueue` na macOS, `epoll` na Linuksie), żeby czekać równocześnie na tysiące gniazd sieciowych.

```mermaid
flowchart LR
    subgraph "Jednowątkowa pętla zdarzeń asyncio"
        L["Event Loop (kqueue / epoll)"] --> T1["Task 1: await httpx.post (czeka na OpenAI)"]
        L --> T2["Task 2: await httpx.post (czeka na Claude)"]
        L --> T3["Task 3: await asyncio.to_thread (CPU w puli wątków)"]
    end
```

Tu pojawia się jednak **najgroźniejsza pułapka przejścia z Go do `asyncio`**: współbieżność w `asyncio` jest **kooperacyjna**, nie wywłaszczająca! Pętla zdarzeń przełącza się z zadania A na zadanie B **wyłącznie w punktach `await`**. Jeśli wewnątrz funkcji `async def` zawołasz synchroniczne `time.sleep(5)`, synchroniczne `requests.post(...)` albo ciężką pętlę parsującą 20 MB PDF w czystym Pythonie bez `await`, **cały proces zamiera na 5 sekund**: żaden inny użytkownik nie dostanie ani jednego tokenu SSE, healthcheck `/health` przestanie odpowiadać, a load balancer (np. Kubernetes `livenessProbe`) zabije kontener!

Policzmy to na konkretnym przykładzie produkcyjnym. Załóżmy, że Twój serwis obsługuje 20 zapytań na sekundę z celem SLO p99 < 150 ms na odpowiedź healthchecku i pierwszym tokenie z cache. Jeśli jeden endpoint wywołuje synchronicznie bibliotekę kompresji lub tokenizer zajmujący 400 ms CPU wprost w `async def`, to wszystkie 8 żądań, które wpadły w tym oknie, czekają dodatkowe 400 ms w kolejce gniazda zanim pętla zdarzeń w ogóle przeczyta ich nagłówki HTTP. Rozwiązanie jest proste:
- dla operacji sieciowych używasz **wyłącznie** klientów asynchronicznych (`httpx.AsyncClient`, `AsyncOpenAI`, `AsyncAnthropic`, `psycopg.AsyncConnection`),
- dla blokujących bibliotek synchronicznych i krótkich operacji CPU/dyskowych używasz **`await asyncio.to_thread(funkcja, arg)`**, które przenosi wykonanie do puli wątków roboczych i oddaje sterowanie pętli zdarzeń (a dla ciężkich, wielosekundowych obliczeń w czystym Pythonie, które trzymają GIL — uruchamiasz osobne procesy robocze przez `ProcessPoolExecutor` lub kilka workerów `uvicorn --workers 4`).

## 2. `TaskGroup`, `asyncio.Semaphore`, timeouty i `CancelledError`

Gdy masz do wysłania 15 lub 100 zapytań do API LLM (np. oceniasz 50 przykładów z *golden datasetu* w Module 10 albo generujesz streszczenia 20 załączników w RAG), odpalanie ich w zwykłej pętli `for p in prompty: await zapytaj(p)` wykonuje je **sekwencyjnie**: przy 2 sekundach na zapytanie 50 wywołań zajmie 100 sekund. Z drugiej strony, bezmyślne odpalenie `asyncio.gather(*(zapytaj(p) for p in prompty))` na 500 elementach naraz wysyła 500 jednoczesnych żądań TCP w tej samej milisekundzie — dostawca API natychmiast zalewa Cię błędami `429 Too Many Requests` i blokuje klucz na minutę.

W nowoczesnym Pythonie 3.12 oba problemy rozwiązujesz dwoma prymitywami:
1. **`asyncio.Semaphore(max_rownoleglych)`:** działa jak licznik przepustek (*worker pool* o rozmiarze $K$, np. 5 lub 10 równoległych połączeń). Instrukcja `async with self._semafor:` wpuszcza do sekcji krytycznej najwyżej `max_rownoleglych` współprogramów naraz; pozostałe grzecznie czekają w kolejce bez zużywania CPU i bez zalewania API. Jeśli 15 zapytań po 20 ms każde idzie przez semafor o pojemności 5, łączny czas spada z $15 \times 20 = 300\text{ ms}$ do ok. $3 \times 20 = 60\text{ ms}$, przy pełnej kontroli nad limitami dostawcy (*rate limits*).
2. **`asyncio.TaskGroup()` (współbieżność strukturalna, odpowiednik `errgroup` z Go):** w przeciwieństwie do starszego `asyncio.gather`, `TaskGroup` gwarantuje, że żadne zadanie w tle nie „wycieknie” po wyjściu z bloku `async with`. Jeśli jedno z zadań w grupie rzuci nieobsłużony wyjątek, `TaskGroup` automatycznie anuluje wszystkie pozostałe zadania w tej grupie (`asyncio.CancelledError`) i czeka na ich czyste zamknięcie, zanim zgłosi błąd wyżej.

> **Pułapka:** `asyncio.CancelledError` w Pythonie 3.12 dziedziczy po `BaseException` (a nie po `Exception`), dokładnie po to, aby zwykłe `except Exception:` go przypadkiem nie połknęło. Jeśli jednak piszesz `try ... finally` lub ręcznie przechwytujesz `CancelledError`, żeby posprzątać zasoby, **zawsze** wywołaj `raise` ponownie — inaczej złamiesz mechanizm timeoutów (`asyncio.timeout(10.0)`) i zamykania `TaskGroup`.

## 3. Klient `httpx`, connection pooling i inteligentny retry w `tenacity`

Dlaczego w profesjonalnym ekosystemie AI używa się **`httpx`** zamiast klasycznego `requests` (oficjalne SDK `openai`, `anthropic` i `google-genai` pod spodem również używają `httpx`!)? Ponieważ `httpx` ma identyczne, nowoczesne API synchroniczne i asynchroniczne, natywnie obsługuje HTTP/2, streaming linii `aiter_lines()` oraz konfigurowalną pulę połączeń TCP/TLS (`httpx.Limits`).

Kluczowy szczegół wydajnościowy, który często umyka w prototypach: **nigdy nie twórz nowego `async with httpx.AsyncClient()` wewnątrz funkcji wywoływanej dla każdego zapytania LLM**. Za każdym razem, gdy tworzysz nowego klienta, płacisz pełny koszt nawiązania połączenia TCP + uzgodnienia TLS (*handshake*) z serwerem w USA/UE — to zbędne **60–150 ms** na każde pojedyncze wywołanie! Zamiast tego tworzysz **jednego** współdzielonego klienta `AsyncClient` na czas życia serwisu (z jawnym `max_connections` i `max_keepalive_connections`), a `httpx` ponownie używa otwartych połączeń keep-alive.

Drugi filar odporności to biblioteka **`tenacity`**. Wywołania chmurowych modeli LLM regularnie kończą się przejściowymi błędami: `429 Too Many Requests` (chwilowy limit RPM/TPM), `502`/`503`/`529` (przeciążenie klastra GPU po stronie dostawcy) oraz sporadycznym resetem połączenia sieciowego. Jeśli ponowisz żądanie natychmiast w sztywnej pętli albo równocześnie ze wszystkimi innymi workerami (zjawisko *thundering herd*), tylko pogłębisz awarię. `wait_exponential_jitter(multiplier=..., max=...)` wydłuża czas oczekiwania wykładniczo i dodaje losowe rozproszenie (*jitter*), rozkładając ponowienia w czasie.

Równie ważna jest reguła przeciwna: **nigdy nie ponawiaj trwałych błędów klienta (`400 Bad Request`, `401 Unauthorized`, `403 Forbidden`, `422`)**. Jeśli wysłałeś niepoprawny schemat JSON albo przekroczyłeś maksymalne okno kontekstu modelu, czwarta próba za 2 sekundy zwróci dokładnie ten sam błąd `400` — ale marnuje czas użytkownika, zapycha sloty semafora i sztucznie nabija liczniki błędów. W naszym kodzie wyraźnie rozdzielamy dwie klasy wyjątków (`BladPrzejsciowyAPI` vs `BladTrwalyAPI`) i przekazujemy do `tenacity` predykat `_czy_blad_do_ponowienia`, który przepuszcza wyłącznie błędy przejściowe i sieciowe.

## 4. Kompletny kod, deterministyczne testy `respx` i test mutacyjny

Jak przetestować retry na `429` → `503` → `200`, brak ponawiania `400`, limit semafora i streaming SSE bez wysyłania ani jednego pakietu do prawdziwego internetu? Służy do tego biblioteka **`respx`**, która przechwytuje wywołania na poziomie transportu `httpx` i pozwala zdefiniować deterministyczne sekwencje odpowiedzi (`side_effect=[Response(429), Response(503), Response(200)]`) lub własną funkcję asynchroniczną zliczającą aktywne równoległe żądania.

Poniżej znajdują się kompletne pliki z `code/01-async-httpx/`.

```toml
# plik: 01-async-httpx/pyproject.toml
[project]
name = "m02-async-httpx"
version = "0.1.0"
description = "Moduł 2, Lekcja 1: asyncio, Semaphore, TaskGroup, httpx, tenacity i respx."
requires-python = ">=3.12"
dependencies = [
    "httpx>=0.28.0",
    "tenacity>=9.0.0",
]

[dependency-groups]
dev = [
    "mypy>=1.14.0",
    "pytest>=8.3.0",
    "pytest-asyncio>=0.25.0",
    "respx>=0.22.0",
    "ruff>=0.9.0",
]

[tool.ruff]
target-version = "py312"
line-length = 100

[tool.ruff.lint]
select = ["E", "F", "I", "UP", "B", "SIM"]

[tool.mypy]
python_version = "3.12"
strict = true
warn_unreachable = true

[tool.pytest.ini_options]
testpaths = ["."]
asyncio_mode = "auto"
asyncio_default_fixture_loop_scope = "function"
```

```python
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
```

```python
# plik: 01-async-httpx/test_klient_async.py
"""Deterministyczne testy asynchroniczne w pytest-asyncio + respx."""

from __future__ import annotations

import asyncio

import httpx
import pytest
import respx

from klient_async import (
    BladTrwalyAPI,
    OdpornyKlientLLM,
    policz_cpu_bez_blokowania_petli,
)


@respx.mock
async def test_retry_na_429_i_503_zakonczony_sukcesem() -> None:
    trasa = respx.post("https://api.example.test/v1/complete").mock(
        side_effect=[
            httpx.Response(429, json={"error": "rate_limit"}),
            httpx.Response(503, json={"error": "overloaded"}),
            httpx.Response(200, json={"text": "odpowiedź po ponowieniu"}),
        ]
    )

    async with OdpornyKlientLLM(
        "https://api.example.test",
        max_prob=3,
        bazowe_opoznienie_s=0.005,
    ) as klient:
        wynik = await klient.zapytaj("Cześć")

    assert wynik == "odpowiedź po ponowieniu"
    assert trasa.call_count == 3


@respx.mock
async def test_nie_ponawia_bledu_400() -> None:
    trasa = respx.post("https://api.example.test/v1/complete").mock(
        return_value=httpx.Response(400, text="invalid_schema")
    )

    async with OdpornyKlientLLM(
        "https://api.example.test",
        max_prob=4,
        bazowe_opoznienie_s=0.005,
    ) as klient:
        with pytest.raises(BladTrwalyAPI, match="HTTP 400"):
            await klient.zapytaj("zły payload")

    # Krytyczne: błąd 400 nigdy nie wolno ponawiać!
    assert trasa.call_count == 1


@respx.mock
async def test_semafor_ogranicza_rownoleglosc_do_pieciu() -> None:
    aktywne = 0
    maks_aktywne = 0

    async def obsluz(request: httpx.Request) -> httpx.Response:
        nonlocal aktywne, maks_aktywne
        aktywne += 1
        maks_aktywne = max(maks_aktywne, aktywne)
        await asyncio.sleep(0.02)
        aktywne -= 1
        return httpx.Response(200, json={"text": f"ok:{request.content.decode()}"})

    respx.post("https://api.example.test/v1/complete").mock(side_effect=obsluz)

    prompty = [f"pytanie-{i}" for i in range(15)]
    async with OdpornyKlientLLM("https://api.example.test", max_rownoleglych=5) as klient:
        wyniki = await klient.zapytaj_wszystkie(prompty)

    assert len(wyniki) == 15
    assert [w.indeks for w in wyniki] == list(range(15))
    assert maks_aktywne <= 5
    assert maks_aktywne >= 2


@respx.mock
async def test_streaming_sse_linia_po_linii() -> None:
    cialo = "data: Ala\n\ndata:  ma\n\ndata:  kota\n\ndata: [DONE]\n\n"
    respx.post("https://api.example.test/v1/stream").mock(
        return_value=httpx.Response(200, text=cialo)
    )

    async with OdpornyKlientLLM("https://api.example.test") as klient:
        fragmenty = [f async for f in klient.strumieniuj_linie("test")]

    assert "".join(fragmenty) == "Ala ma kota"


async def test_to_thread_nie_blokuje_petli_zdarzen() -> None:
    wynik_cpu, ticki = await asyncio.gather(
        policz_cpu_bez_blokowania_petli(20_000),
        asyncio.sleep(0.01, result="petla_zyje"),
    )
    assert wynik_cpu > 0
    assert ticki == "petla_zyje"
```

Uruchomienie weryfikacji w `02-python-async-fastapi-dane/code/01-async-httpx`:

```bash
cd 02-python-async-fastapi-dane/code/01-async-httpx
uv sync
uv run ruff check .
uv run mypy .
uv run pytest -v
```

Wszystkie 5 testów przeszło w `0.93s` z zerem ostrzeżeń (`httpx==0.29.0`, `tenacity==9.2.1`, `respx==0.23.1`, `pytest-asyncio==1.5.0`). W **teście mutacyjnym** celowo dopisaliśmy `BladTrwalyAPI` do listy wyjątków ponawianych w `_czy_blad_do_ponowienia`. Test `test_nie_ponawia_bledu_400` natychmiast wyleciał (`AssertionError: assert 4 == 1`), udowadniając, że błędna polityka retry wysłałaby 4 bezsensowne żądania dla trwałego błędu HTTP 400 (szczegóły w [dzienniku weryfikacji](weryfikacja/01-gil-asyncio-i-httpx-respx.md)).

## Ćwiczenia

1. **Globalny timeout na całą serię ponowień:** W obecnej wersji `OdpornyKlientLLM` parametr `timeout_s` dotyczy pojedynczej próby HTTP, więc przy `max_prob=3` i `timeout_s=10.0` łączne oczekiwanie może przekroczyć 30 sekund. Owiń pętlę `AsyncRetrying` w metodzie `zapytaj` konstrukcją `async with asyncio.timeout(calosciowy_timeout_s):` i napisz test sprawdzający, że przekroczenie całkowitego budżetu czasu rzuca `TimeoutError`.
2. **Semafor na zewnątrz czy wewnątrz `AsyncRetrying`?** Spójrz na `zapytaj()`: `async with self._semafor:` obejmuje obecnie całą pętlę `AsyncRetrying`, w tym czas uśpienia backoffu. Oceń tę decyzję projektową: co się dzieje, gdy 5 równoległych zadań dostanie naraz `429` i zaśnie na 4 sekundy — czy trzymanie semafora podczas spania jest wadą, czy zaletą? Kiedy warto go zwolnić przed spaniem?
3. **Obsługa nagłówka `Retry-After`:** Dostawcy API (szczególnie OpenAI i Anthropic) przy odpowiedzi `429` często odsyłają nagłówek `Retry-After: 2`. Wyjaśnij, w jaki sposób można rozszerzyć `BladPrzejsciowyAPI` o pole `retry_after_s: float | None` tak, aby własna strategia czekania w `tenacity` szanowała czas podany przez serwer zamiast ślepo zgadywać.

<details>
<summary>Rozwiązania referencyjne</summary>

1. **Globalny timeout na wszystkie próby:**
   ```python
   async with asyncio.timeout(calosciowy_timeout_s):
       async for proba in AsyncRetrying(...):
           with proba:
               return await self._wywolaj_raz(prompt)
   ```
   W Pythonie 3.12 `asyncio.timeout(...)` anuluje bieżące `await` i rzuca wbudowany `TimeoutError`, gwarantując twardy górny limit SLO dla użytkownika końcowego niezależnie od liczby ponowień.

2. **Semafor obejmujący backoff vs zwalniany przed spaniem:**
   - Gdy upstream zwraca `429 Too Many Requests`, trzymanie zajętego slotu semafora podczas spania jest **zaletą (naturalny backpressure)** — powstrzymuje kolejne 50 oczekujących zadań przed uderzeniem w już przeciążony limit RPM dostawcy.
   - Zwalnianie semafora przed backoffem ma sens głównie przy niezależnych, sporadycznych błędach `502` po stronie konkretnego hosta (gdy inne żądania z kolejki mają dużą szansę przejść na inny serwer), ale wtedy wymaga osobnego mechanizmu *circuit breaker* lub *token bucket*.

3. **Wsparcie dla `Retry-After`:**
   - W `_wywolaj_raz` odczytujesz `odp.headers.get("Retry-After")` i parsujesz na `float` (z ograniczeniem np. `min(val, 30.0)`), zapisując w `BladPrzejsciowyAPI(msg, retry_after_s=...)`.
   - Do `AsyncRetrying(wait=...)` przekazujesz własną klasę dziedziczącą po `tenacity.wait.wait_base`, której metoda `__call__(retry_state)` sprawdza `exc = retry_state.outcome.exception()` — jeśli `retry_after_s` jest ustawione, zwraca `retry_after_s + losowy_jitter`, a w przeciwnym razie deleguje do `wait_exponential_jitter`.

</details>

## Ściągawka

| Potrzeba w systemie AI | Prymityw Pythona 3.12 | Odpowiednik w Go | Pułapka |
| :--- | :--- | :--- | :--- |
| Równoległe wywołania sieciowe | `asyncio` + `httpx.AsyncClient` | goroutines + `http.Client` | Jedno `time.sleep` lub `requests` zamraża całą pętlę! |
| Limit równoległych zapytań do API | `asyncio.Semaphore(N)` | Buforowany kanał `make(chan struct{}, N)` | Bez limitu 500 zadań naraz wywoła lawinę `429` |
| Strukturalna grupa zadań | `async with asyncio.TaskGroup()` | `errgroup.WithContext` | Nie tłum `CancelledError` w `except` |
| Ciężka funkcja synchroniczna / CPU | `await asyncio.to_thread(fn, ...)` | Goroutine na puli OS threads | Czysty Python CPU nadal dzieli GIL (wtedy użyj procesów) |
| Ponawianie błędów `429`/`5xx` | `tenacity.AsyncRetrying` + jitter | Pętla z `time.After` i backoff | Nigdy nie ponawiaj HTTP `400`/`401`/`403` |
| Testy sieciowe bez internetu | `respx` + `pytest-asyncio` | `httptest.NewServer` | Pamiętaj o `asyncio_default_fixture_loop_scope` |

## Podsumowanie

1. CPython 3.12 ma GIL, więc w jednym procesie tylko jeden wątek wykonuje bajtkod naraz — jednak w aplikacjach LLM zdominowanych przez I/O jednowątkowa pętla `asyncio` z `httpx.AsyncClient` bez trudu obsługuje setki równoległych połączeń przy ułamku zużycia RAM wątków OS.
2. Współbieżność `asyncio` jest kooperacyjna: wszelkie blokujące operacje synchroniczne musisz wyeliminować albo oddelegować do `asyncio.to_thread`, inaczej zamrozisz wszystkich użytkowników naraz.
3. Połączenie `httpx.AsyncClient` (współdzielona pula keep-alive), `asyncio.Semaphore`, `asyncio.TaskGroup` oraz selektywnego retry w `tenacity` (wyłącznie dla `429`/`5xx`, nigdy dla `400`) to podstawowy wzorzec każdego produkcyjnego klienta LLM, a `respx` pozwala zweryfikować go w 100% deterministycznie.

---

**Poprzednia lekcja:** [Moduł 1, Lekcja 3: `Pydantic v2` pod spodem (Rust, dyskryminowane unie, JSON Schema) i `pytest`](../01-python-podstawy-i-pydantic/03-pydantic-v2-i-pytest.md) · **Następna lekcja:** [2. Produkcyjny serwer `FastAPI`: `lifespan`, SSE i detekcja rozłączenia klienta](02-fastapi-sse-i-rozlaczenia.md) · [Spis treści modułu](README.md) · [Spis treści serii](../README.md)
