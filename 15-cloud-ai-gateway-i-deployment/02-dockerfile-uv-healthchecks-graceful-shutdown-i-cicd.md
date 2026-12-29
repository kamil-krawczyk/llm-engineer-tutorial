---
id: llm-eng-15-02
title: Produkcyjny Deployment — multi-stage Dockerfile z uv, healthz/readyz, Graceful Shutdown i CI/CD
difficulty: zaawansowany
section: Część VI — Fine-tuning, Serving GPU, Chmura i Multimodalność
prerequisites:
  - 01-chmura-enterprise-bedrock-vertex-azure-i-ai-gateway.md
---

# 2. Produkcyjny Deployment: multi-stage `Dockerfile` z `uv`, `/healthz`/`/readyz`, Graceful Shutdown i CI/CD

## Informacje o module

- **Poziom trudności:** zaawansowany.
- **Wymagania wstępne:** [Lekcja 1: Chmura Enterprise i AI Gateway](01-chmura-enterprise-bedrock-vertex-azure-i-ai-gateway.md) oraz [Moduł 2: FastAPI SSE](../02-python-async-fastapi-dane/02-fastapi-sse-i-rozlaczenia.md).
- **Cele nauki:** Po tej lekcji potrafisz:
  1. Rozróżnić sondy **`/healthz` (liveness)** i **`/readyz` (readiness)** w Kubernetesie / Cloud Run oraz wdrożyć **Graceful Shutdown** (`draining`) chroniący otwarte strumienie SSE podczas wdrożeń.
  2. Zbudować lekki, bezpieczny **multi-stage `Dockerfile` z `uv`** działający jako użytkownik `non-root` (`appuser`) z szybkim cache warstw zależności.
  3. Zaprojektować pełny potok **GitHub Actions CI/CD** łączący `ruff`, `mypy --strict`, `pytest` i bramkę **AI Eval Gate**.

---

Aplikacje LLM mają jedną fundamentalną cechę odróżniającą je od klasycznych mikroserwisów REST/CRUD: **pojedyncze żądanie strumieniowe SSE, WebSocket lub wielokrokowy przebieg agentowy trwa 5–60 sekund** zamiast 15 milisekund. Jeśli spakujesz taką aplikację `FastAPI` w naiwny kontener i wdrożysz nową wersję na Kubernetesie, AWS ECS lub Google Cloud Run, każdy *rolling update* brutalnie zerwie połączenia dziesiątkom użytkowników w połowie generowania odpowiedzi — a przy źle napisanych sondach zdrowia potrafi nawet wywołać kaskadowy restart całego klastra!

W tej lekcji przejdziemy przez trzy elementy, które odróżniają profesjonalne wdrożenie produkcyjne od prototypu: poprawny podział sond `/healthz` vs `/readyz` z mechanizmem **Graceful Shutdown (*draining*)**, utwardzony **multi-stage `Dockerfile` z `uv`** oraz zautomatyzowany potok **CI/CD z bramką AI Eval Gate**.

## 1. Dlaczego domyślny kontener Pythona urywa strumienie AI podczas wdrożenia

W Kubernetesie (oraz podobnych orkiestratorach jak ECS/Cloud Run) działają dwa zupełnie różne rodzaje sond i **nigdy nie wolno ich łączyć w jeden endpoint `/health`**:

1. **Sonda żywotności (`/healthz` — *Liveness Probe*):** odpowiada wyłącznie na pytanie: *„Czy proces Pythona i pętla zdarzeń `asyncio` nadal żyją, czy też wpadły w zakleszczenie (deadlock)?”*. Jeśli `/healthz` zawiedzie kilka razy z rzędu, Kubernetes **zabija i restartuje kontener**.
   - **Krytyczna zasada:** `/healthz` **NIGDY** nie sprawdza zewnętrznych zależności (OpenAI API, Qdrant, Redis, Postgres)! Jeśli baza Qdrant zaliczy 10-sekundowy zanik sieci, a Twój `/healthz` zwróci `500`, Kubernetes zacznie masowo zabijać wszystkie zdrowe pody `FastAPI` (`CrashLoopBackOff`), zamieniając drobną czkawkę sieciową w pełną awarię systemu!
2. **Sonda gotowości (`/readyz` — *Readiness Probe*):** odpowiada na pytanie: *„Czy ten pod powinien teraz dostawać NOWY ruch z Load Balancera?”*. Jeśli `/readyz` zwróci `503`, Kubernetes **nie zabija poda** — po prostu wykreśla jego adres IP z listy aktywnych endpointów serwisu.
   - `/readyz` zwraca `503` w dokładnie dwóch sytuacjach: (a) gdy krytyczna zależność (np. Postgres/Qdrant) jest niedostępna (`zaleznosci_ok = False`), albo (b) gdy pod otrzymał `SIGTERM` i wszedł w tryb **zamykania (`zamykanie = True` / *draining*)**.
3. **Sekwencja bezprzerwowego zamykania (*Graceful Shutdown* dla SSE):**
   - Gdy uruchamiasz wdrożenie nowej wersji, Kubernetes wysyła do starego poda sygnał `SIGTERM` i równolegle usuwa go z tablicy routingu *kube-proxy* / Ingress.
   - Aplikacja w `lifespan` natychmiast ustawia `zamykanie = True` (więc `/readyz` od razu zwraca `503`, a endpoint `/v1/stream` odrzuca ewentualne spóźnione nowe żądania z kodem `503`, pozwalając load balancerowi ponowić je na nowym podzie).
   - Jednocześnie `lifespan` oraz flaga `--timeout-graceful-shutdown 30` w `uvicorn` utrzymują proces przy życiu, dopóki licznik `aktywne_strumienie` nie spadnie do `0` (albo nie upłynie limit czasu). Każde otwarte połączenie SSE spokojnie dogrywa ostatnie tokeny i zamyka się czystym `data: [DONE]`.
   - **Ważna pułapka Kubernetes (*preStop sleep*):** propagacja usunięcia poda w *kube-proxy* i zewnętrznych Load Balancerach (ALB/Ingress) trwa zazwyczaj 2–5 sekund asynchronicznie względem `SIGTERM`. Dlatego w produkcyjnym manifeście K8s obok `terminationGracePeriodSeconds: 45` dodaje się często prosty hook `lifecycle.preStop: exec: ["sleep", "5"]`, dający sieci czas na przełączenie nowego ruchu zanim `uvicorn` zamknie gniazdo nasłuchujące.

```mermaid
flowchart LR
    T["SIGTERM (rolling update)"] --> D["zamykanie = True"]
    D --> R["/readyz -> HTTP 503 (LB odcina nowy ruch)"]
    D --> W["Oczekiwanie aż aktywne_strumienie == 0 (max 30s)"]
    W --> E["Czyste wyjście procesu (0 urwanych SSE)"]
```

## 2. Multi-stage `Dockerfile` z `uv` — dlaczego każdy wiersz ma znaczenie

Klasyczny „tutorialowy” `Dockerfile` (`FROM python:3.12`, `COPY . .`, `RUN pip install -r requirements.txt`) działa wolno, produkuje ogromne obrazy (~1 GB) z kompilatorami C i uruchamia kod jako `root` (UID 0). Nasz produkcyjny **multi-stage `Dockerfile`** poniżej stosuje pięć najlepszych praktyk inżynierskich:

1. **Podział na dwa etapy (`AS builder` → `AS runtime`):** w etapie `builder` kopiujemy binarkę `uv` z oficjalnego obrazu `ghcr.io/astral-sh/uv:0.6` i instalujemy zależności do `/app/.venv`. Do finalnego obrazu `runtime` kopiujemy **wyłącznie gotowy katalog `/app`** — bez samego `uv`, bez cache pakietów i bez zbędnych narzędzi budowania, co minimalizuje rozmiar obrazu i powierzchnię ataku CVE.
2. **Kolejność warstw pod szybki cache CI:** najpierw wykonujemy `COPY pyproject.toml ./` i `RUN uv sync --no-dev --no-install-project` (w repozytorium z lockfile również `uv.lock` + flaga `--frozen` gwarantująca 100% powtarzalność wersji!), a dopiero **w kolejnym kroku** `COPY prod_app.py ./`. Dzięki temu edycja kodu Pythona wykorzystuje cache Dockera i odbudowuje obraz w ~2 sekundy zamiast pobierać wszystkie koła binarne od nowa.
3. **`UV_COMPILE_BYTECODE=1` i `UV_LINK_MODE=copy`:** pierwsza zmienna kompiluje pliki `.pyc` w trakcie budowania obrazu (przyspiesza *cold start* kontenera na Cloud Run / K8s o kilkaset milisekund!), a druga wymusza kopiowanie plików zamiast hardlinków (bezpieczne między warstwami OverlayFS).
4. **`USER appuser` (UID 10001) oraz `PYTHONUNBUFFERED=1`:** proces nigdy nie działa jako `root`, a wyłączone buforowanie `stdout`/`stderr` gwarantuje, że logi JSON/OTel trafiają natychmiast do kolektora (Fluent Bit / CloudWatch / Loki) zamiast zginąć w buforze przy nagłym `OOMKill`.
5. **Forma tablicowa `CMD ["uvicorn", ...]` (exec form):** uruchamia `uvicorn` bezpośrednio jako **PID 1** bez pośredniego `/bin/sh -c`. Gdybyś użył formy tekstowej (`CMD uvicorn ...`), powłoka `sh` połknęłaby sygnał `SIGTERM` i Twój `graceful shutdown` nigdy by się nie uruchomił!

## 3. Potok CI/CD z bramką AI Eval Gate (GitHub Actions)

Produkcyjny serwis AI wdrażamy przez potok CI/CD (taki jak w [`.github/workflows/ci.yml`](../.github/workflows/ci.yml)), który łączy klasyczną inżynierię oprogramowania z testami specyficznymi dla AI:
1. **Bramka statyczna (~5 s):** `uv run ruff check .` (styl i potencjalne błędy) oraz `uv run mypy .` w trybie `strict = true` (pełne bezpieczeństwo typów).
2. **Bramka testów i bezpieczeństwa (~10 s):** `uv run pytest -q` obejmujący testy jednostkowe, sondy `/healthz`/`/readyz`, testy RBAC, PII Vault, Prompt Injection i deterministyczne Evals za \$0.
3. **Bramka AI Eval Gate (PR / Nightly):** porównanie metryk na *Golden Dataset* (Moduł 11) z bazową wersją — regresja wiarygodności cytowań albo wzrost liczby wycieków bezpieczeństwa blokuje merge Pull Requesta.
4. **Build i skan kontenera:** zbudowanie multi-stage obrazu, skan podatności (np. `trivy`), przypięcie digestem `@sha256:` i bezprzerwowy *rolling update*.

## 4. Kompletny kod, `Dockerfile` i weryfikacja

Poniższy pakiet `02-prod-deployment` zawiera pełny, uruchamialny serwis `FastAPI` ze stanem `StanUslugiAI`, obsługą `draining` w `lifespan`, licznikiem `aktywne_strumienie` chronionym blokiem `try ... finally` (dzięki czemu nawet zerwanie połączenia po stronie klienta nie „zablokuje” licznika powyżej zera!) oraz kompletny multi-stage `Dockerfile`:

```toml
# plik: 02-prod-deployment/pyproject.toml
[project]
name = "m15-prod-deployment"
version = "0.1.0"
description = "Moduł 15, Lekcja 2: Produkcyjny FastAPI (healthz/readyz, graceful shutdown SSE), multi-stage Dockerfile i CI/CD."
requires-python = ">=3.12"
dependencies = [
    "fastapi>=0.115.0",
    "pydantic>=2.10.0",
    "uvicorn>=0.34.0",
]

[dependency-groups]
dev = [
    "httpx>=0.28.0",
    "mypy>=1.14.0",
    "pytest>=8.3.0",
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
```

```python
# plik: 02-prod-deployment/prod_app.py
"""Produkcyjny serwis FastAPI AI: /healthz, /readyz, stan draining i graceful shutdown dla SSE."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass

from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse


@dataclass
class StanUslugiAI:
    gotowa: bool = True
    zamykanie: bool = False
    aktywne_strumienie: int = 0
    zaleznosci_ok: bool = True


def utworz_serwis_produkcyjny(stan: StanUslugiAI | None = None) -> FastAPI:
    """Tworzy aplikację z sondami Kubernetes (/healthz, /readyz) i bezpiecznym domykaniem SSE."""
    stan_uslugi = stan or StanUslugiAI()

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        stan_uslugi.gotowa = True
        stan_uslugi.zamykanie = False
        yield
        # Graceful shutdown: najpierw odetnij nowy ruch w /readyz, potem poczekaj na strumienie
        stan_uslugi.zamykanie = True
        stan_uslugi.gotowa = False
        for _ in range(20):
            if stan_uslugi.aktywne_strumienie <= 0:
                break
            await asyncio.sleep(0.05)

    app = FastAPI(title="Production AI Service", lifespan=lifespan)
    app.state.stan = stan_uslugi

    @app.get("/healthz")
    def liveness() -> dict[str, str]:
        """Liveness probe: zawsze szybki 200, dopóki proces Pythona żyje."""
        return {"status": "alive"}

    @app.get("/readyz")
    def readiness() -> dict[str, object]:
        """Readiness probe: zwraca 503 podczas zamykania lub awarii DB/Redis/Qdrant."""
        if stan_uslugi.zamykanie or not stan_uslugi.gotowa or not stan_uslugi.zaleznosci_ok:
            raise HTTPException(
                status_code=503,
                detail={
                    "status": "not_ready",
                    "draining": stan_uslugi.zamykanie,
                    "dependencies_ok": stan_uslugi.zaleznosci_ok,
                },
            )
        return {"status": "ready", "active_streams": stan_uslugi.aktywne_strumienie}

    @app.get("/v1/stream")
    async def stream_tokens(pytanie: str = "ping") -> StreamingResponse:
        if stan_uslugi.zamykanie:
            raise HTTPException(status_code=503, detail="Serwer w trakcie zamykania (draining).")

        async def generator() -> AsyncIterator[str]:
            stan_uslugi.aktywne_strumienie += 1
            try:
                for tok in ("Odpowiedź", "na:", pytanie):
                    yield f"data: {tok}\n\n"
                yield "data: [DONE]\n\n"
            finally:
                stan_uslugi.aktywne_strumienie -= 1

        return StreamingResponse(generator(), media_type="text/event-stream")

    return app
```

```python
# plik: 02-prod-deployment/test_prod_app.py
"""Testy sond Kubernetes (/healthz, /readyz), stanu draining i licznika aktywnych strumieni."""

from __future__ import annotations

from fastapi.testclient import TestClient

from prod_app import StanUslugiAI, utworz_serwis_produkcyjny


def test_healthz_i_readyz_w_stanie_normalnym_oraz_awarii_zaleznosci() -> None:
    stan = StanUslugiAI()
    app = utworz_serwis_produkcyjny(stan)

    with TestClient(app) as client:
        assert client.get("/healthz").status_code == 200
        odp_ready = client.get("/readyz")
        assert odp_ready.status_code == 200
        assert odp_ready.json()["status"] == "ready"

        # Symulacja utraty połączenia z Qdrant/Postgres -> /readyz = 503, ale /healthz = 200!
        stan.zaleznosci_ok = False
        assert client.get("/healthz").status_code == 200
        assert client.get("/readyz").status_code == 503


def test_draining_odrzuca_nowe_strumienie_i_zeruje_licznik_po_zakonczeniu() -> None:
    stan = StanUslugiAI()
    app = utworz_serwis_produkcyjny(stan)

    with TestClient(app) as client:
        odp = client.get("/v1/stream", params={"pytanie": "test"})
        assert odp.status_code == 200
        assert "[DONE]" in odp.text
        assert stan.aktywne_strumienie == 0

        stan.zamykanie = True
        assert client.get("/readyz").status_code == 503
        assert client.get("/v1/stream").status_code == 503
```

```dockerfile
# plik: 02-prod-deployment/Dockerfile
# Multi-stage produkcyjny Dockerfile dla FastAPI AI + uv (non-root, cache warstw, graceful shutdown)
FROM python:3.12-slim AS builder

COPY --from=ghcr.io/astral-sh/uv:0.6 /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy

COPY pyproject.toml ./
RUN uv sync --no-dev --no-install-project
COPY prod_app.py ./

FROM python:3.12-slim AS runtime

RUN useradd --create-home --uid 10001 appuser
WORKDIR /app
COPY --from=builder --chown=appuser:appuser /app /app
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1

USER appuser
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz')"

CMD ["uvicorn", "prod_app:utworz_serwis_produkcyjny", "--factory", "--host", "0.0.0.0", "--port", "8000", "--timeout-graceful-shutdown", "30"]
```

### Co dokładnie weryfikują dwa testy integracyjne

- `test_healthz_i_readyz_w_stanie_normalnym_oraz_awarii_zaleznosci` dowodzi kluczowej separacji: po przestawieniu `stan.zaleznosci_ok = False` (symulacja awarii Qdranta lub Postgresa) `/readyz` natychmiast zwraca `503`, zdejmując pod z load balancera, podczas gdy `/healthz` nadal zwraca `200`, chroniąc klaster przed pętlą restartów.
- `test_draining_odrzuca_nowe_strumienie_i_zeruje_licznik_po_zakonczeniu` potwierdza pełny cykl życia strumienia SSE (`[DONE]`, powrót `aktywne_strumienie == 0` w `finally`) oraz to, że w stanie `zamykanie = True` zarówno `/readyz`, jak i `/v1/stream` deterministycznie zwracają `503`.

> [!NOTE] [TODO: DOCKER]
> Zbudowanie obrazu `docker build -t prod-ai-service .` i uruchomienie go lokalnie na porcie `8000` z weryfikacją `curl http://localhost:8000/readyz` wykonasz w Fazie 2 po uruchomieniu lokalnego Dockera.

Szczegóły weryfikacji w [dzienniku weryfikacji](weryfikacja/02-dockerfile-uv-healthchecks-graceful-shutdown-i-cicd.md).

## Ćwiczenia

1. **Dlaczego `/healthz` NIE sprawdza bazy Qdrant:** Wyjaśnij szczegółowo, jaką kaskadową awarię wywołałbyś w Kubernetesie, gdybyś sprawdził połączenie do Qdranta lub OpenAI API w `/healthz` (liveness) zamiast w `/readyz` (readiness).
2. **Parametr `terminationGracePeriodSeconds` w Kubernetesie:** Jeśli Twój agent potrafi strumieniować odpowiedź do 45 sekund, jak ustawisz `terminationGracePeriodSeconds` w manifeście Deployment, `--timeout-graceful-shutdown` w `uvicorn` oraz hook `preStop`?
3. **Dlaczego `CMD` w formie tablicy JSON (exec form):** Co się stanie podczas wdrożenia na Kubernetesie, jeśli w `Dockerfile` napiszesz `CMD uvicorn prod_app:utworz_serwis_produkcyjny --factory ...` bez nawiasów kwadratowych?

<details>
<summary>Rozwiązania referencyjne</summary>

1. **Kaskadowa awaria przy złym `/healthz`:**
   - Gdy Qdrant lub OpenAI zaliczy 10-sekundowy zanik sieci, Kubernetes zobaczy porażkę `/healthz` na wszystkich podach API naraz i zacznie je masowo zabijać i restartować (`CrashLoopBackOff`). Po powrocie Qdranta wszystkie pody jednocześnie uderzą w niego falą zimnych startów (*thundering herd*). Problemy zależności zewnętrznych zgłaszamy **wyłącznie** w `/readyz` (i to tylko dla baz krytycznych, nigdy dla pojedynczego zewnętrznego dostawcy LLM, jeśli mamy fallback!).
2. **Dobór czasów zamykania:**
   - Przykładowa bezpieczna konfiguracja: hook `preStop: sleep 5` (czas na propagację usunięcia IP w Load Balancerze), `--timeout-graceful-shutdown 50` w `uvicorn` oraz `terminationGracePeriodSeconds: 65` w Kubernetesie (`5s + 50s + 10s zapasu`), dzięki czemu Kubernetes nigdy nie wyśle `SIGKILL` przed zakończeniem `draining`.
3. **Pułapka *shell form* w `CMD`:**
   - Zapis `CMD uvicorn ...` (bez nawiasów kwadratowych) uruchamia `/bin/sh -c "uvicorn ..."` jako **PID 1**. Domyślny `/bin/sh` w kontenerach Debian/slim **nie przekazuje sygnału `SIGTERM` do procesów potomnych** — więc `uvicorn` nigdy nie dowie się o zamykaniu, nie przełączy `/readyz` na `503` i po upływie `terminationGracePeriodSeconds` zostanie brutalnie zabity przez `SIGKILL`, urywając wszystkie otwarte strumienie SSE.

</details>

## Ściągawka

| Element wdrożenia | Dobra praktyka AI | Błąd juniorsko-prototypowy |
| :--- | :--- | :--- |
| Sondy K8s | `/healthz` (proces) oddzielone od `/readyz` (DB + draining) | Jedno `/health` sprawdzające API OpenAI |
| Zamykanie SSE | `draining` + `preStop` + `--timeout-graceful-shutdown` + `exec form` CMD | `shell form` CMD + natychmiastowy `SIGKILL` urywający odpowiedzi |
| `Dockerfile` | Multi-stage + `uv sync --no-dev` + `UV_COMPILE_BYTECODE=1` + `USER appuser` | Pojedynczy obraz jako `root` z `pip install` przy każdej zmianie |
| Logi w kontenerze | `PYTHONUNBUFFERED=1` + strukturalny JSON / OTel | Buforowane `print()` ginące przy `OOMKill` |

## Podsumowanie

1. Rozdzielenie `/healthz` i `/readyz` wraz ze stanem `draining` oraz poprawnym przekazaniem `SIGTERM` (exec form `CMD`) chroni długie strumienie SSE przed zerwaniem przy każdym wdrożeniu.
2. Multi-stage `Dockerfile` z `uv`, kompilacją bytecode'u i użytkownikiem `non-root` daje szybkie buildy w CI i bezpieczny runtime.
3. Ten sam produkcyjny szkielet wpinamy w kompletny Projekt Flagowy w [Module 17](../17-projekt-flagowy-enterprise-copilot/01-architektura-adr-i-wdrozenie-enterprise-copilot.md).

---

**Poprzednia lekcja:** [1. Chmura Enterprise (AWS Bedrock, GCP Vertex AI, Azure Foundry) i AI Gateway (`LiteLLM Proxy`)](01-chmura-enterprise-bedrock-vertex-azure-i-ai-gateway.md) · **Następny moduł:** [Moduł 16: Multimodalność (Vision / Dokumenty) i Realtime Voice Agents](../16-multimodal-i-voice-agents/README.md) · [Spis treści modułu](README.md) · [Spis treści serii](../README.md)
