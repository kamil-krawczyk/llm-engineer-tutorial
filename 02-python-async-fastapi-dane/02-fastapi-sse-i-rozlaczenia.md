---
id: llm-eng-02-02
title: Produkcyjny serwer FastAPI, streaming SSE i detekcja rozłączenia klienta
difficulty: Średni
section: Część I — Wbudowany kurs: Produkcyjny Python dla AI / LLM Engineera
prerequisites:
  - 01-gil-asyncio-i-httpx-respx.md
---

# 2. Produkcyjny serwer `FastAPI`: `lifespan`, SSE i detekcja rozłączenia klienta

## Informacje o module

- **Poziom trudności:** Średni.
- **Wymagania wstępne:** [Lekcja 1: GIL, `asyncio`, `httpx` i `respx`](01-gil-asyncio-i-httpx-respx.md) oraz [Pydantic v2](../01-python-podstawy-i-pydantic/03-pydantic-v2-i-pytest.md). Nie musisz znać `Flask`, `Django` ani `Starlette`.
- **Cele nauki:** Po tej lekcji potrafisz:
  1. Zaprojektować cykl życia serwisu `FastAPI` z użyciem `lifespan` (zamiast przestarzałego `on_event`) i wstrzykiwania zależności (`Depends`) — oraz uniknąć realnej pułapki `from __future__ import annotations` z zagnieżdżonymi zależnościami.
  2. Zaimplementować endpoint **Server-Sent Events (SSE)** zwracający tokeny na bieżąco (`StreamingResponse`, `text/event-stream`, wyłączenie buforowania reverse proxy `X-Accel-Buffering: no`).
  3. Zabezpieczyć budżet API przez wykrywanie rozłączenia klienta (`await request.is_disconnected()`) i udowodnić na policzonym przykładzie oraz w teście mutacyjnym, ile pieniędzy marnuje brak tej kontroli.
  4. Przetestować cały serwer ASGI in-process przez `httpx.ASGITransport` bez stawiania portów TCP oraz wdrożyć strukturalne logowanie JSON.

---

Kiedy użytkownik wpisuje pytanie w interfejsie czatu AI, wygenerowanie pełnej, 800-tokenowej odpowiedzi modelu frontier zajmuje od 8 do 20 sekund. Jeśli Twój backend `FastAPI` najpierw czeka na cały tekst z API i dopiero potem zwraca zwykły JSON `200 OK`, użytkownik patrzy w pusty spinner przez kilkanaście sekund, uznaje, że aplikacja się zawiesiła i naciska „Odśwież” albo zamyka kartę przeglądarki. Co gorsza — jeśli Twój serwer nie sprawdza, czy klient nadal słucha połączenia, po zamknięciu karty nadal generuje i opłaca pozostałe setki tokenów w pustkę!

W tej lekcji zbudujemy produkcyjny szkielet bramy API w `FastAPI`, który od pierwszego dnia rozwiązuje wszystkie cztery problemy spotykane na produkcji: czyste zarządzanie zasobami przez `lifespan`, rygorystyczną walidację żądań w `Pydantic v2`, strumieniowanie **Server-Sent Events (SSE)** obniżające odczuwalne opóźnienie (*TTFT*) z kilkunastu sekund do ułamka sekundy oraz natychmiastowe przerywanie generacji po rozłączeniu klienta.

## 1. Cykl życia `lifespan`, Dependency Injection i pułapka PEP 563

W aplikacjach AI serwis niemal zawsze utrzymuje drogie, współdzielone zasoby: pulę połączeń do PostgreSQL (`pgvector`), klienta `httpx.AsyncClient` z otwartymi gniazdami keep-alive do OpenAI/Anthropic, pulę połączeń Redis czy globalny `asyncio.Semaphore`. W starszych poradnikach `FastAPI` zobaczysz dekoratory `@app.on_event("startup")` i `@app.on_event("shutdown")`, które zostały oficjalnie oznaczone jako przestarzałe, bo nie gwarantowały dzielenia stanu między fazą startu i zamykania oraz utrudniały poprawne sprzątanie zasobów w przypadku wyjątku.

Nowoczesnym standardem jest asynchroniczny menedżer kontekstu **`@asynccontextmanager async def lifespan(app: FastAPI)`**. Wszystko przed instrukcją `yield` wykonuje się **raz przy starcie serwera** (przed przyjęciem pierwszego żądania HTTP), a wszystko w bloku `finally:` po `yield` wykonuje się **gwarantowanie przy zatrzymaniu serwera** (np. na sygnale `SIGTERM` podczas rolling-deploymentu w Kubernetesie). Dzięki temu masz jedną, czystą ścieżkę otwierania i zamykania klientów sieciowych.

Dostęp do tego współdzielonego stanu w endpointach realizujemy przez wbudowany system **wstrzykiwania zależności** (*Dependency Injection*): `stan: Annotated[StanAplikacji, Depends(pobierz_stan)]`. Podczas wywołania endpointu `FastAPI` automatycznie uruchamia `pobierz_stan(request)` i przekazuje jego wynik do handlera — a w testach możesz podmienić zależność jedną linijką w `app.dependency_overrides` bez dotykania kodu produkcyjnego.

> **Pułapka:** Podczas weryfikacji tej lekcji w `FastAPI 0.170.2` trafiliśmy na klasyczny, bardzo podstępny błąd produkcyjny połączenia `from __future__ import annotations` (PEP 563) z funkcją `Depends(...)` zdefiniowaną lokalnie wewnątrz fabryki `utworz_aplikacje()`. Gdy włączysz odroczone adnotacje (`from __future__ import annotations`), napis `"Annotated[StanAplikacji, Depends(pobierz_stan)]"` jest rozwiązywany przez `FastAPI` w **globalnej przestrzeni nazw modułu**. Jeśli `pobierz_stan` istnieje tylko lokalnie wewnątrz innej funkcji, `FastAPI` nie potrafi jej znaleźć, traktuje parametr `stan` jak brakujące pole zapytania HTTP i odrzuca każde żądanie tajemniczym błędem `422 Unprocessable Entity`! Reguła jest prosta: **funkcje zależności dla `Depends(...)` oraz modele `Pydantic` zawsze definiuj na poziomie modułu (top-level)**, nigdy wewnątrz funkcji fabrykującej.

## 2. Jak działa Server-Sent Events (SSE) i dlaczego bije WebSockets w czacie tekstowym

Do jednokierunkowego przesyłania tokenów z serwera AI do przeglądarki lub aplikacji mobilnej (Flutter/Dart, React) istnieją dwa protokoły: **WebSockets** oraz **Server-Sent Events (SSE)**. W Modułach 18–17 użyjemy WebSockets tam, gdzie komunikacja musi być pełnodupleksowa (dwukierunkowy dźwięk w czasie rzeczywistym i przerwanie *barge-in*). Jednak dla standardowego czatu tekstowego, analizy dokumentów i strumieniowania zdarzeń agenta **SSE jest bezkonkurencyjnym wyborem produkcyjnym**:
- Działa po zwykłym żądaniu HTTP/1.1 lub HTTP/2 (`Content-Type: text/event-stream`), więc przechodzi przez wszystkie korporacyjne firewalle, bramy API, load balancery i standardowe nagłówki autoryzacji `Authorization: Bearer ...` bez specjalnego upgrade'u protokołu.
- Ma banalny, czytelny dla człowieka format ramek tekstowych: każda ramka to opcjonalna linia `event: <nazwa>`, linia `data: <JSON>` i **dwa znaki nowej linii** (`\n\n`) oznaczające koniec zdarzenia.
- W `FastAPI` wystarczy zwrócić `StreamingResponse(generator_sse(), media_type="text/event-stream")`, gdzie `generator_sse` jest asynchronicznym generatorem (`async def` z `yield`) poznanym w poprzedniej lekcji — serwer wypycha każdą ramkę do gniazda TCP natychmiast po `yield`, bez buforowania całej odpowiedzi w RAM.

```mermaid
sequenceDiagram
    participant C as Klient (Flutter / Web)
    participant P as Reverse Proxy (Nginx)
    participant F as FastAPI (SSE)
    C->>F: POST /v1/chat/stream (JSON)
    F-->>C: 200 OK (text/event-stream, X-Accel-Buffering: no)
    loop Dla każdego tokenu
        F->>F: await request.is_disconnected()?
        F-->>P: event: token / data: {"tekst":"tok_0"}
        P-->>C: natychmiastowe przekazanie ramki
    end
    C-xF: Zamknięcie karty (TCP FIN)
    F->>F: is_disconnected() == True -> natychmiastowy return!
```

Zwróć uwagę na dwa nagłówki HTTP w naszym `StreamingResponse`: `"Cache-Control": "no-cache"` oraz **`"X-Accel-Buffering": "no"`**. Ten drugi nagłówek jest ratunkiem na produkcji: domyślna konfiguracja Nginx i wielu ingressów Kubernetes buforuje odpowiedź w blokach po 4–8 KiB zanim wyśle ją do klienta. Bez `X-Accel-Buffering: no` Twój streaming lokalnie będzie działał idealnie, a po wdrożeniu na produkcję użytkownicy znów zobaczą 10-sekundowe zacięcie, po którym cała odpowiedź wyskoczy jednym blokiem!

## 3. Detekcja rozłączenia klienta (`is_disconnected`) — policzona ekonomia

Policzmy, ile realnie kosztuje pominięcie jednej instrukcji `if await request.is_disconnected(): return`. Załóżmy, że Twój asystent obsługuje 20 000 zapytań dziennie ze średnią generacją 1 200 tokenów wyjściowych po cenie \$15 / 1M tokenów wyjściowych. Jeśli choćby 15% użytkowników przerywa odpowiedź po pierwszych 100 tokenach (klikają „Stop”, zamykają kartę albo wysyłają doprecyzowane pytanie), to bez przerywania strumienia po stronie serwera generujesz codziennie w próżnię:

$$20\thinspace 000 \times 0{,}15 \times 1\thinspace 100 = 3\thinspace 300\thinspace 000\text{ zmarnowanych tokenów wyjściowych dziennie}$$

Przy cenie \$15 / 1M tokenów to **\$49,50 dziennie**, czyli niemal **\$1 500 miesięcznie** spalane na tokeny, których nikt nigdy nie zobaczy — plus niepotrzebne zajmowanie slotów `asyncio.Semaphore` i limitów TPM dostawcy przez osierocone żądania! Kiedy w pętli generatora SSE sprawdzasz `await request.is_disconnected()` (a w Modułach 4–5 zamykasz w tym momencie strumień klienta OpenAI/Anthropic/Gemini), generacja zatrzymuje się natychmiast, slot semafora wraca do puli, a strukturalny log JSON rejestruje dokładnie liczbę zaoszczędzonych tokenów.

Kiedy **nie** przerywać operacji po rozłączeniu klienta? Wtedy, gdy użytkownik uruchomił **długotrwałe zadanie asynchroniczne w tle** (np. wygenerowanie 20-stronicowego raportu PDF zapisywanego w bazie, który klient odbierze później z historii). W takim przypadku endpoint powinien od razu zwrócić `202 Accepted` z `job_id`, a zadanie wykonać niezależnie od połączenia HTTP w workerze — nie w strumieniu SSE.

## 4. Kompletny kod serwera, testy in-process `ASGITransport` i test mutacyjny

Zwróć uwagę na sposób testowania w `test_serwer_sse.py`: używamy `httpx.ASGITransport(app=app)` w połączeniu z `async with app.router.lifespan_context(app):`. Dzięki temu cały test uruchamia pełny stos ASGI (`FastAPI` + routing + walidacja `Pydantic v2` + `lifespan` + `StreamingResponse`) w tym samym procesie i tej samej pętli `asyncio`, bez otwierania portów TCP i bez ryzykownych wyścigów czasowych przy podnoszeniu `uvicorn`. Cały zestaw 5 testów wykonuje się w **0,12 sekundy**.

```toml
# plik: 02-fastapi-sse/pyproject.toml
[project]
name = "m02-fastapi-sse"
version = "0.1.0"
description = "Moduł 2, Lekcja 2: produkcyjny FastAPI z lifespan, SSE, is_disconnected i JSON logami."
requires-python = ">=3.12"
dependencies = [
    "fastapi>=0.115.0",
    "httpx>=0.28.0",
    "pydantic>=2.10.0",
    "uvicorn>=0.34.0",
]

[dependency-groups]
dev = [
    "mypy>=1.14.0",
    "pytest>=8.3.0",
    "pytest-asyncio>=0.25.0",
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
# plik: 02-fastapi-sse/serwer_sse.py
"""Produkcyjny serwer FastAPI ze streamingiem SSE, semaforem i detekcją rozłączenia klienta."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

logger = logging.getLogger("llm_sse_api")


def zaloguj_json(zdarzenie: str, **pola: object) -> str:
    """Buduje strukturalny wpis logu JSON (łatwy do parsowania przez ELK/Datadog/Loki)."""
    rekord: dict[str, object] = {"event": zdarzenie, **pola}
    linia = json.dumps(rekord, ensure_ascii=False)
    logger.info(linia)
    return linia


class ZapytanieCzatu(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prompt: str = Field(min_length=1, max_length=4000)
    max_tokenow: int = Field(default=6, ge=1, le=200)
    opoznienie_tokenu_s: float = Field(default=0.01, ge=0.0, le=1.0)


class StanAplikacji:
    """Współdzielony stan cyklu życia aplikacji zarządzany w `lifespan`."""

    def __init__(self, max_rownoleglych: int = 5) -> None:
        self.semafor = asyncio.Semaphore(max_rownoleglych)
        self.wygenerowane_tokeny_lacznie: int = 0
        self.przerwane_strumienie: int = 0
        self.aktywny: bool = False


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Nowoczesny cykl życia FastAPI (zastępuje przestarzałe `on_event`)."""
    stan = StanAplikacji(max_rownoleglych=5)
    stan.aktywny = True
    app.state.stan = stan
    zaloguj_json("server_start", max_rownoleglych=5)
    try:
        yield
    finally:
        stan.aktywny = False
        zaloguj_json(
            "server_stop",
            wygenerowane_tokeny=stan.wygenerowane_tokeny_lacznie,
            przerwane_strumienie=stan.przerwane_strumienie,
        )


def pobierz_stan(request: Request) -> StanAplikacji:
    """Dependency Injection: pobiera współdzielony stan zainicjowany w `lifespan`."""
    stan: StanAplikacji = request.app.state.stan
    return stan


def utworz_aplikacje() -> FastAPI:
    app = FastAPI(title="LLM SSE Streaming Gateway", lifespan=lifespan)

    @app.get("/health")
    async def health(stan: Annotated[StanAplikacji, Depends(pobierz_stan)]) -> dict[str, object]:
        return {
            "status": "ok" if stan.aktywny else "shutting_down",
            "przerwane_strumienie": stan.przerwane_strumienie,
        }

    @app.post("/v1/chat/stream")
    async def chat_stream(
        zadanie: ZapytanieCzatu,
        request: Request,
        stan: Annotated[StanAplikacji, Depends(pobierz_stan)],
    ) -> StreamingResponse:
        async def generator_sse() -> AsyncIterator[str]:
            start = time.perf_counter()
            wygenerowano = 0
            async with stan.semafor:
                for idx in range(zadanie.max_tokenow):
                    # Krytyczna oszczędność kosztów: sprawdź, czy klient nadal słucha!
                    if await request.is_disconnected():
                        stan.przerwane_strumienie += 1
                        zaloguj_json(
                            "client_disconnected",
                            wygenerowane_tokeny=wygenerowano,
                            zaoszczedzone_tokeny=zadanie.max_tokenow - wygenerowano,
                        )
                        return

                    if zadanie.opoznienie_tokenu_s > 0:
                        await asyncio.sleep(zadanie.opoznienie_tokenu_s)

                    wygenerowano += 1
                    stan.wygenerowane_tokeny_lacznie += 1
                    payload = json.dumps(
                        {"typ": "token", "idx": idx, "tekst": f"tok_{idx}"},
                        ensure_ascii=False,
                    )
                    yield f"event: token\ndata: {payload}\n\n"

                czas_ms = round((time.perf_counter() - start) * 1000.0, 2)
                koniec = json.dumps(
                    {"typ": "done", "tokeny_wyjsciowe": wygenerowano, "czas_ms": czas_ms},
                    ensure_ascii=False,
                )
                zaloguj_json("stream_completed", tokeny=wygenerowano, czas_ms=czas_ms)
                yield f"event: done\ndata: {koniec}\n\n"

        return StreamingResponse(
            generator_sse(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    return app


app = utworz_aplikacje()
```

```python
# plik: 02-fastapi-sse/test_serwer_sse.py
"""Testy serwera FastAPI SSE: lifespan, walidacja Pydantic, streaming i rozłączenie klienta."""

from __future__ import annotations

import json

import httpx
import pytest
from fastapi import Request

from serwer_sse import StanAplikacji, utworz_aplikacje, zaloguj_json


async def test_health_i_lifespan_inicjalizuje_stan() -> None:
    app = utworz_aplikacje()
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            odp = await client.get("/health")

    assert odp.status_code == 200
    assert odp.json()["status"] == "ok"


async def test_chat_stream_wysyla_poprawne_zdarzenia_sse() -> None:
    app = utworz_aplikacje()
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            linie: list[str] = []
            async with client.stream(
                "POST",
                "/v1/chat/stream",
                json={"prompt": "Wytłumacz SSE", "max_tokenow": 4, "opoznienie_tokenu_s": 0.0},
            ) as odp:
                assert odp.status_code == 200
                assert odp.headers["content-type"].startswith("text/event-stream")
                async for linia in odp.aiter_lines():
                    if linia.startswith("data: "):
                        linie.append(linia[6:])

    zdarzenia = [json.loads(x) for x in linie]
    assert len(zdarzenia) == 5  # 4 tokeny + 1 zdarzenie done
    assert zdarzenia[0]["typ"] == "token"
    assert zdarzenia[-1]["typ"] == "done"
    assert zdarzenia[-1]["tokeny_wyjsciowe"] == 4


async def test_rozlaczenie_klienta_zatrzymuje_generacje_i_tnie_koszty(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = utworz_aplikacje()
    licznik_sprawdzen = 0

    async def symuluj_rozlaczenie(self: Request) -> bool:
        nonlocal licznik_sprawdzen
        licznik_sprawdzen += 1
        # Klient rozłącza się po 2 pierwszych tokenach z żądanych 20
        return licznik_sprawdzen > 2

    monkeypatch.setattr(Request, "is_disconnected", symuluj_rozlaczenie)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            odp = await client.post(
                "/v1/chat/stream",
                json={
                    "prompt": "Długa odpowiedź",
                    "max_tokenow": 20,
                    "opoznienie_tokenu_s": 0.0,
                },
            )
        stan: StanAplikacji = app.state.stan
        assert odp.status_code == 200
        assert stan.wygenerowane_tokeny_lacznie == 2
        assert stan.przerwane_strumienie == 1


async def test_odrzucone_nieznane_pole_w_zadaniu_422() -> None:
    app = utworz_aplikacje()
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            odp = await client.post(
                "/v1/chat/stream",
                json={"prompt": "Cześć", "nieznane_pole": 123},
            )
    assert odp.status_code == 422


def test_strukturalne_logowanie_zwraca_poprawny_json() -> None:
    linia = zaloguj_json("test_event", koszt_usd=0.012, model="claude-sonnet")
    parsed = json.loads(linia)
    assert parsed["event"] == "test_event"
    assert parsed["koszt_usd"] == 0.012
```

Uruchomienie testów i serwera w `02-python-async-fastapi-dane/code/02-fastapi-sse`:

```bash
cd 02-python-async-fastapi-dane/code/02-fastapi-sse
uv sync
uv run ruff check .
uv run mypy .
uv run pytest -v
# Opcjonalnie uruchomienie serwera HTTP lokalnie:
# uv run uvicorn serwer_sse:app --reload --port 8000
```

Wszystkie 5 testów przeszło w `0.12s` bez błędów i ostrzeżeń. W **teście mutacyjnym** celowo wyłączyliśmy sprawdzanie rozłączenia (`if False:` zamiast `if await request.is_disconnected():`). Test `test_rozlaczenie_klienta_zatrzymuje_generacje_i_tnie_koszty` natychmiast padł z komunikatem `assert 20 == 2` — serwer spalił 10× więcej tokenów po wyjściu użytkownika (szczegóły w [dzienniku weryfikacji](weryfikacja/02-fastapi-sse-i-rozlaczenia.md)).

## Ćwiczenia

1. **Identyfikator korelacji (*request_id*):** Dodaj do każdego zdarzenia logowania JSON (`stream_completed`, `client_disconnected`) oraz do zdarzenia SSE `done` unikalny `request_id = str(uuid.uuid4())` (albo pobrany z nagłówka `X-Request-ID`, jeśli klient go przysłał). Przetestuj w `pytest`, że przesłany nagłówek `X-Request-ID: req-123` wraca w końcowej ramce SSE.
2. **Obsługa błędów w trakcie otwartego strumienia SSE:** Zastanów się, co się dzieje, gdy kod HTTP `200 OK` i nagłówki `text/event-stream` zostały już wysłane do przeglądarki, a przy 5. tokenie upstream OpenAI rzuca `TimeoutError`. Czy serwer może jeszcze zmienić kod statusu HTTP na `504`? Jak poprawnie przekazać błąd klientowi w protokole SSE?
3. **Podmiana zależności w testach (`dependency_overrides`):** Napisz krótki test w `test_serwer_sse.py`, który przez `app.dependency_overrides[pobierz_stan] = lambda: StanAplikacji(max_rownoleglych=1)` wstrzykuje własny stan bez uruchamiania `lifespan` i sprawdza endpoint `/health`.

<details>
<summary>Rozwiązania referencyjne</summary>

1. **Propagacja `X-Request-ID`:**
   - W handlerze `chat_stream` odczytujesz `req_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())`.
   - Przekazujesz `request_id=req_id` do `zaloguj_json(...)` oraz do słownika `koniec` w ramce `event: done`. Ułatwia to później korelację logów backendu z trace'em w Langfuse.

2. **Błąd w połowie strumienia SSE:**
   - **Nie** — nagłówki HTTP wraz z kodem `200 OK` zostały już wysłane po łączu TCP w momencie zwrócenia `StreamingResponse`. Nie da się ich cofnąć ani zmienić na `504`.
   - Wzorcem produkcyjnym jest otoczenie wnętrza `generator_sse()` blokiem `try ... except Exception as err:` i wysłanie dedykowanej ramki błędu protokołu aplikacji: `yield f"event: error\ndata: {json.dumps({'typ': 'error', 'kod': 'upstream_timeout'})}\n\n"`, a następnie bezpieczne zamknięcie generatora (i zalogowanie pełnego błędu po stronie serwera).

3. **Wstrzykiwanie przez `dependency_overrides`:**
   ```python
   async def test_dependency_override() -> None:
       app = utworz_aplikacje()
       testowy_stan = StanAplikacji(max_rownoleglych=1)
       testowy_stan.aktywny = True
       app.dependency_overrides[pobierz_stan] = lambda: testowy_stan
       transport = httpx.ASGITransport(app=app)
       async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
           odp = await client.get("/health")
       assert odp.status_code == 200
       assert odp.json()["status"] == "ok"
   ```

</details>

## Ściągawka

| Element produkcyjnego `FastAPI` | Jak to robimy | Dlaczego ma znaczenie w AI |
| :--- | :--- | :--- |
| Cykl życia aplikacji | `@asynccontextmanager async def lifespan(app)` | Jedna współdzielona pula `httpx`/DB i pewne sprzątanie przy `SIGTERM` |
| Wstrzykiwanie zależności | `Annotated[T, Depends(fn)]` (definiowane top-level!) | Czysta architektura, łatwe podmiany w testach, brak błędu PEP 563 |
| Streaming odpowiedzi | `StreamingResponse(..., media_type="text/event-stream")` | Obniża odczuwalny czas odpowiedzi z 15 s do ~0,3 s (TTFT) |
| Wyłączenie bufora proxy | Nagłówek `X-Accel-Buffering: no` | Zapobiega sklejaniu tokenów przez Nginx/Ingress |
| Zatrzymanie osieroconych żądań | `if await request.is_disconnected(): return` | Oszczędza kilkadziesiąt % budżetu tokenów przy porzuceniu czatu |
| Testy integracyjne ASGI | `httpx.ASGITransport(app=app)` | Szybkie testy end-to-end w 0,1 s bez otwierania portów |

## Podsumowanie

1. `lifespan` zastępuje przestarzałe `on_event` i stanowi jedyne właściwe miejsce do inicjalizacji i zamykania współdzielonych klientów sieciowych, baz danych oraz semaforów współbieżności.
2. W `FastAPI` przy `from __future__ import annotations` funkcje dla `Depends(...)` definiuj zawsze na poziomie modułu, aby uniknąć błędów `422` przy rozwiązywaniu typów.
3. Streaming **SSE** z nagłówkiem `X-Accel-Buffering: no` oraz sprawdzaniem `await request.is_disconnected()` radykalnie poprawia UX i jednocześnie chroni budżet przed spalaniem tokenów dla rozłączonych klientów.

---

**Poprzednia lekcja:** [1. GIL, `asyncio`, odporny klient `httpx`, `tenacity` i testy `respx`](01-gil-asyncio-i-httpx-respx.md) · **Następna lekcja:** [3. Matematyka wektorów w `numpy` (wektoryzacja vs pętla) i analiza ewaluacji w `pandas`](03-numpy-pandas-wektory-i-ewaluacje.md) · [Spis treści modułu](README.md) · [Spis treści serii](../README.md)
