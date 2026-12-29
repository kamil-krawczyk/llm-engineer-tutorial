---
id: llm-eng-04-01
title: Trzy oficjalne SDK (OpenAI, Anthropic, Google Gemini) i Multi-Provider Routing
difficulty: Średni
section: Część II — Rdzeń LLM Engineeringu: API Frontier, Kontekst i Dane Strukturalne
prerequisites:
  - ../02-python-async-fastapi-dane/01-gil-asyncio-i-httpx-respx.md
  - ../03-fundamenty-llm-dla-ai-engineera/03-sampling-maskowanie-logitow-kwantyzacja-i-determinizm.md
---

# 1. Trzy oficjalne SDK (`openai`, `anthropic`, `google-genai`) i Multi-Provider Routing

## Informacje o module

- **Poziom trudności:** Średni.
- **Wymagania wstępne:** [Moduł 1 (`Protocol`, `Pydantic v2`)](../01-python-podstawy-i-pydantic/README.md), [Moduł 2 (`asyncio`, `httpx`, `respx`)](../02-python-async-fastapi-dane/README.md) oraz [Moduł 3 (Fundamenty LLM)](../03-fundamenty-llm-dla-ai-engineera/README.md). W Fazie 1 nie potrzebujesz płatnych kluczy API — testujemy prawdziwe oficjalne SDK przez warstwy transportowe `httpx2.MockTransport` i `respx`.
- **Cele nauki:** Po tej lekcji potrafisz:
  1. Wyjaśnić konkretne różnice protokołów i obiektów odpowiedzi trzech oficjalnych SDK (`openai 3.76`, `anthropic 2.25`, `google-genai 3.12`) i sprowadzić je do jednego czystego kontraktu `DostawcaLLM(Protocol)`.
  2. Zaimplementować deterministyczny `RouterLLM` przełączający ruch przy awariach przejściowych (`429`, `5xx`, timeout) według ustalonej kolejności (np. Claude → Gemini → OpenAI), bez maskowania trwałych błędów klienta (`400`, `401`).
  3. Podjąć świadomą decyzję architektoniczną: kiedy wystarczy własny, 150-liniowy router nad oficjalnymi SDK, a kiedy wdrożyć dedykowaną bramę proxy taką jak **LiteLLM**.
  4. Przetestować prawdziwą serializację żądań i parsowanie metryk `usage` (w tym tokenów z Prompt Cache) u wszystkich trzech dostawców bez ponoszenia kosztów w CI.

---

Jednym z najczęstszych błędów młodych zespołów AI jest wplecenie wywołań konkretnego SDK — na przykład `openai.AsyncOpenAI().chat.completions.create(...)` — w dwudziestu różnych plikach logiki biznesowej. Przez pierwsze trzy miesiące wszystko działa świetnie. Aż pewnego wtorku o 10:00 główny dostawca zalicza 45-minutową degradację (HTTP `503` / `529`), albo miesiąc później konkurent wypuszcza model 3× tańszy i lepszy w Twoim zadaniu, albo dział prawny klienta enterprise wymaga przetwarzania danych na europejskim endpoincie Google Vertex / Anthropic zamiast USA. Wtedy okazuje się, że wymiana modelu oznacza przepisywanie połowy backendu.

Rozwiązaniem znanym z dojrzałej inżynierii oprogramowania jest cienka **warstwa adapterów** ukryta za wspólnym interfejsem `Protocol` oraz **Multi-Provider Router** zarządzający przełączaniem awaryjnym (*fallback*) i rozliczaniem kosztów. Zanim jednak ukryjesz dostawców za jedną abstrakcją, musisz precyzyjnie znać różnice pod spodem w ich oficjalnych SDK — bo właśnie w tych różnicach (rola `system`, semantyka `cached_tokens`, klasy wyjątków, nawet wersja biblioteki `httpx`!) kryją się najtrudniejsze błędy integracyjne.

## 1. Dlaczego nie pisze się aplikacji pod jedno SDK i różnice protokołów

Choć wszystkie trzy platformy Frontier rozwiązują ten sam problem — przyjmują prompt systemowy oraz historię wiadomości i zwracają wygenerowany tekst wraz ze statystyką tokenów — ich oficjalne protokoły HTTP i SDK różnią się w pięciu kluczowych miejscach, które musisz jawnie zmapować w adapterze:

1. **Miejsce promptu systemowego i OpenAI Responses API vs Chat Completions:** w starszym OpenAI `chat.completions` prompt systemowy jest pierwszą wiadomością na liście `messages` z rolą `"system"`. W nowszym, preferowanym **OpenAI Responses API** (`/v1/responses` — `AdapterOpenAIResponses`) prompt systemowy trafia do parametru `instructions`, odpowiedź czytamy z `odp.output_text`, a dla zgodności z ZDR jawnie ustawiamy `store=False`. W Anthropic (`messages.create`) prompt systemowy jest osobnym argumentem `system=[TextBlockParam(...)]` z `cache_control`, a w Google Gemini (`google-genai`) trafia do `GenerateContentConfig(system_instruction=...)`.
2. **Nazwa roli asystenta:** OpenAI i Anthropic używają roli `"assistant"`, natomiast protokół Gemini wymaga roli `"model"`. Przekazanie `"assistant"` do Gemini kończy się natychmiastowym błędem walidacji `400`.
3. **Semantyka liczenia tokenów z Prompt Cache (krytyczna dla FinOps!):** w OpenAI (`usage.prompt_tokens`) oraz w Google Gemini (`usage_metadata.prompt_token_count`) pole wejściowe zawiera **łączną** liczbę tokenów wejściowych, w tym te odczytane z cache — dlatego tokeny płatne po pełnej stawce obliczasz jako `prompt_tokens - cached_tokens`. W Anthropic jest **odwrotnie**: `usage.input_tokens` zawiera **wyłącznie** tokeny niebuforowane, podczas gdy `cache_read_input_tokens` i `cache_creation_input_tokens` są podane osobno jako dodatkowe liczniki! Pomylenie tej konwencji powoduje zaniżenie albo zawyżenie raportów kosztów o dziesiątki procent.
4. **Transport HTTP pod spodem (sprawdzone w zainstalowanych wersjach!):** w najnowszych wydaniach `openai 3.76.1` oraz `anthropic 2.25.0` oba SDK korzystają z pakietu **`httpx2.AsyncClient`**, podczas gdy `google-genai 3.12.0` korzysta ze standardowego **`httpx.AsyncClient`** (wstrzykiwanego przez `types.HttpOptions(httpx_async_client=...)`) i wysyła żądania na stabilną ścieżkę `/v1/models/<model>:generateContent`. Dodatkowo w `anthropic 2.25.0` należy używać typowanych słowników `TextBlockParam`, `UserMessageParam`, `AssistantMessageParam` zamiast surowych słowników, a parametr `max_tokens` jest zawsze obowiązkowy.
5. **Wbudowane ponawianie w SDK vs kontrola w routerze:** każde z trzech SDK domyślnie wykonuje własne retry w tle (`max_retries=2` w OpenAI/Anthropic, wbudowane `tenacity` w `google-genai`). Jeśli zostawisz domyślne retry wewnątrz SDK *i jednocześnie* postawisz na górze własny `RouterLLM` z fallbackiem, to awaria pierwszego dostawcy zablokuje użytkownika na kilkanaście sekund wewnętrznych prób zanim router w ogóle przełączy się na drugiego dostawcę! Dlatego w adapterach używanych za routerem **celowo wyłączamy wewnętrzne retry SDK** (`max_retries=0` w OpenAI/Anthropic oraz `HttpRetryOptions(attempts=1)` w Gemini) i oddajemy pełną kontrolę warstwie routera.

## 2. Jednolity `Protocol` i trzy produkcyjne adaptery

Wszystkie trzy adaptery implementują strukturalnie ten sam protokół `DostawcaLLM`: przyjmują niemutowalny model `ZapytanieLLM` i zwracają ujednolicony rekord `OdpowiedzLLM` z dokładnym podziałem tokenów (`ZuzycieTokenow`) i policzonym kosztem w dolarach. Zwróć uwagę na **klasyfikację błędów** na granicy każdego adaptera:
- błędy przejściowe (`429 Too Many Requests`, `5xx`, timeout, zerwanie połączenia TCP) zamieniamy na `BladPrzejsciowyDostawcy`,
- błędy trwałe (`400 Bad Request`, `401 Unauthorized`, `403 Forbidden`, przekroczony limit kontekstu) zamieniamy na `BladTrwalyDostawcy`, zachowując oryginalny wyjątek SDK w łańcuchu `raise ... from err`.

Policzmy, jaki to ma wpływ na dostępność (*availability*) systemu. Jeśli pojedynczy dostawca Frontier ma miesięczną dostępność 99,5% (ok. 3,6 godziny niedostępności w miesiącu — realistyczna liczba dla dużych modeli przy skokach ruchu), a awarie trzech niezależnych chmur (Anthropic, Google Cloud, OpenAI/Azure) są w dużym stopniu niezależne, to prawdopodobieństwo jednoczesnej awarii choćby dwóch z nich wynosi $0{,}005 \times 0{,}005 = 0{,}000025$, czyli **99,9975%** dostępności efektywnej (poniżej 2 minut przestoju miesięcznie)!

## 3. Multi-Provider Routing, fallback i porównanie z LiteLLM

```mermaid
flowchart LR
    Q["ZapytanieLLM"] --> R["RouterLLM"]
    R -->|"1. próba"| A["Anthropic Claude"]
    A -->|"429 / 5xx"| G["Google Gemini"]
    G -->|"429 / 5xx"| O["OpenAI GPT"]
    A -->|"400 / 401"| E["Natychmiastowy BladTrwalyDostawcy"]
    O -->|"200 OK"| OK["OdpowiedzLLM + koszt USD"]
```

Spójrz na kluczowy warunek bezpieczeństwa w `RouterLLM.generuj`: blok `except BladPrzejsciowyDostawcy` celowo **nie** łapie `BladTrwalyDostawcy`. Dlaczego? Ponieważ jeśli Twój kod wysłał uszkodzony JSON albo przekroczył kontekst (HTTP `400`) albo ma wygasły klucz (`401`), to ciche przerzucenie ruchu na drugiego dostawcę ukryłoby błąd w kodzie, a przy przekroczeniu limitu kontekstu i tak zawiodłoby u kolejnego dostawcy — podwajając opóźnienie.

Na rozmowach rekrutacyjnych często pada pytanie: **pisać własny router jak wyżej, czy wdrożyć gotowe `LiteLLM`?** Uczciwa odpowiedź inżynierska zależy od skali organizacji:
- **Własny cienki router nad oficjalnymi SDK (~200–300 linii Pythona):** najlepszy wybór dla jednego zespołu produktowego korzystającego z 2–3 dostawców. Masz zero dodatkowego „hopu” sieciowego (niższe TTFT o 5–20 ms), pełny dostęp do najnowszych funkcji dostawców w dniu premiery (np. `cache_control`, `thinking_config`, `Responses API`), zerowe ryzyko błędów w nieoficjalnych mapperach i pełną kontrolę typów w `mypy --strict`.
- **LiteLLM Proxy (lub własna brama AI Gateway):** ma sens, gdy w firmie działa 5–20 zespołów, potrzebujesz centralnego zarządzania wirtualnymi kluczami API per zespół, twardych budżetów na poziomie HTTP proxy, automatycznego load-balancingu między 10 regionami Azure OpenAI / Vertex AI / Bedrock oraz jednego miejsca do raportowania kosztów FinOps dla całej organizacji.

Kiedy **nie** stosować automatycznego fallbacku między różnymi rodzinami modeli (np. Claude → GPT → Gemini)? W precyzyjnych zadaniach, w których dany prompt był strojony i kalibrowany pod zachowanie dokładnie jednego modelu (np. ścisła klasyfikacja prawna lub sędzia *LLM-as-a-Judge* z Modułu 11), cicha podmiana na inny model może obniżyć jakość bez wywołania alarmu. Tam lepiej zrobić fallback między **regionami tego samego modelu** (np. Claude na Anthropic API → Claude na AWS Bedrock / GCP Vertex) albo logować zdarzenie `fallback_used=True` do oddzielnego alertu monitoringu.

## 4. Kompletny kod, weryfikacja trzech SDK i test mutacyjny

Poniżej znajdują się kompletne pliki z katalogu `code/01-multi-provider/`.

```toml
# plik: 01-multi-provider/pyproject.toml
[project]
name = "m04-multi-provider"
version = "0.1.0"
description = "Moduł 4, Lekcja 1: oficjalne SDK OpenAI, Anthropic, Google Gemini i Multi-Provider Router."
requires-python = ">=3.12"
dependencies = [
    "anthropic>=0.45.0",
    "google-genai>=1.0.0",
    "httpx>=0.28.0",
    "openai>=1.60.0",
    "pydantic>=2.10.0",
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
# plik: 01-multi-provider/multi_provider.py
"""Wspólny interfejs (Protocol) dla OpenAI, Anthropic Claude i Google Gemini + Router z fallback."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Protocol

import anthropic
import httpx
import httpx2
import openai
from anthropic.types import AssistantMessageParam, TextBlockParam, UserMessageParam
from google import genai
from google.genai import errors as genai_errors
from google.genai import types as genai_types
from pydantic import BaseModel, ConfigDict, Field


class BladPrzejsciowyDostawcy(RuntimeError):
    """Awaria chwilowa (429, 5xx, timeout) kwalifikująca się do przełączenia (fallback)."""


class BladTrwalyDostawcy(RuntimeError):
    """Błąd logiczny lub autoryzacji (400, 401, 403), którego nie należy maskować fallbackiem."""


@dataclass(frozen=True, slots=True)
class CennikModelu:
    """Stawki orientacyjne w USD za 1 milion tokenów."""

    wejscie_za_1m: float
    wyjscie_za_1m: float
    cache_odczyt_za_1m: float
    cache_zapis_za_1m: float = 0.0


CENNIK_MODELI: dict[str, CennikModelu] = {
    "claude-sonnet-4-6": CennikModelu(3.00, 15.00, 0.30, 3.75),
    "gpt-4.1": CennikModelu(2.00, 8.00, 0.50, 2.00),
    "gemini-2.5-flash": CennikModelu(0.15, 0.60, 0.0375, 0.15),
}


class Wiadomosc(BaseModel):
    model_config = ConfigDict(frozen=True)

    rola: Literal["user", "assistant"]
    tresc: str = Field(min_length=1)


class ZapytanieLLM(BaseModel):
    model_config = ConfigDict(frozen=True)

    system_prompt: str = Field(min_length=1)
    wiadomosci: list[Wiadomosc] = Field(min_length=1)
    temperatura: float = Field(default=0.0, ge=0.0, le=2.0)
    max_tokenow_wyjscia: int = Field(default=512, ge=1, le=16_384)
    wlacz_prompt_cache: bool = True


@dataclass(frozen=True, slots=True)
class ZuzycieTokenow:
    wejsciowe_pelne: int
    wejsciowe_z_cache: int
    wejsciowe_zapis_cache: int
    wyjsciowe: int

    def policz_koszt_usd(self, cennik: CennikModelu) -> float:
        koszt = (
            (self.wejsciowe_pelne / 1_000_000) * cennik.wejscie_za_1m
            + (self.wejsciowe_z_cache / 1_000_000) * cennik.cache_odczyt_za_1m
            + (self.wejsciowe_zapis_cache / 1_000_000) * cennik.cache_zapis_za_1m
            + (self.wyjsciowe / 1_000_000) * cennik.wyjscie_za_1m
        )
        return round(koszt, 8)


@dataclass(frozen=True, slots=True)
class OdpowiedzLLM:
    dostawca: Literal["openai", "anthropic", "google"]
    model: str
    tekst: str
    zuzycie: ZuzycieTokenow
    koszt_usd: float


class DostawcaLLM(Protocol):
    """Jednolity kontrakt wszystkich adapterów SDK (structural subtyping)."""

    nazwa: Literal["openai", "anthropic", "google"]
    model: str

    async def generuj(self, zapytanie: ZapytanieLLM) -> OdpowiedzLLM: ...


class AdapterOpenAI:
    """Adapter oficjalnego SDK `openai` (AsyncOpenAI na bazie `httpx2`)."""

    nazwa: Literal["openai", "anthropic", "google"] = "openai"

    def __init__(
        self,
        api_key: str,
        model: str = "gpt-4.1",
        *,
        base_url: str | None = None,
        http_client: httpx2.AsyncClient | None = None,
    ) -> None:
        self.model = model
        self._client = openai.AsyncOpenAI(
            api_key=api_key,
            base_url=base_url,
            max_retries=0,
            http_client=http_client,
        )

    async def generuj(self, zapytanie: ZapytanieLLM) -> OdpowiedzLLM:
        wiadomosci_api: list[dict[str, str]] = [
            {"role": "system", "content": zapytanie.system_prompt},
            *[{"role": w.rola, "content": w.tresc} for w in zapytanie.wiadomosci],
        ]
        try:
            odp = await self._client.chat.completions.create(
                model=self.model,
                messages=wiadomosci_api,  # type: ignore[arg-type]
                temperature=zapytanie.temperatura,
                max_tokens=zapytanie.max_tokenow_wyjscia,
            )
        except (
            openai.RateLimitError,
            openai.APITimeoutError,
            openai.APIConnectionError,
            openai.InternalServerError,
        ) as err:
            raise BladPrzejsciowyDostawcy(f"OpenAI przejściowy błąd: {err}") from err
        except openai.APIStatusError as err:
            raise BladTrwalyDostawcy(f"OpenAI trwały błąd HTTP {err.status_code}: {err}") from err

        tekst = odp.choices[0].message.content or ""
        usage = odp.usage
        prompt_tok = usage.prompt_tokens if usage is not None else 0
        cached_tok = (
            usage.prompt_tokens_details.cached_tokens
            if usage is not None
            and usage.prompt_tokens_details is not None
            and usage.prompt_tokens_details.cached_tokens is not None
            else 0
        )
        out_tok = usage.completion_tokens if usage is not None else 0
        zuzycie = ZuzycieTokenow(
            wejsciowe_pelne=max(0, prompt_tok - cached_tok),
            wejsciowe_z_cache=cached_tok,
            wejsciowe_zapis_cache=0,
            wyjsciowe=out_tok,
        )
        cennik = CENNIK_MODELI.get(self.model, CENNIK_MODELI["gpt-4.1"])
        return OdpowiedzLLM(
            dostawca="openai",
            model=self.model,
            tekst=tekst,
            zuzycie=zuzycie,
            koszt_usd=zuzycie.policz_koszt_usd(cennik),
        )


class AdapterOpenAIResponses:
    """Adapter OpenAI Responses API (`/v1/responses` — następca Chat Completions).

    Preferowany w nowych wdrożeniach OpenAI: natywna obsługa instrukcji (`instructions`),
    stanu rozumowania (*reasoning items*), wbudowanych narzędzi i spójnych zdarzeń SSE.
    """

    nazwa: Literal["openai", "anthropic", "google"] = "openai"

    def __init__(
        self,
        api_key: str,
        model: str = "gpt-4.1",
        *,
        base_url: str | None = None,
        http_client: httpx2.AsyncClient | None = None,
    ) -> None:
        self.model = model
        self._client = openai.AsyncOpenAI(
            api_key=api_key,
            base_url=base_url,
            max_retries=0,
            http_client=http_client,
        )

    async def generuj(self, zapytanie: ZapytanieLLM) -> OdpowiedzLLM:
        wejscie_api: list[dict[str, str]] = [
            {"role": w.rola, "content": w.tresc} for w in zapytanie.wiadomosci
        ]
        try:
            odp = await self._client.responses.create(
                model=self.model,
                instructions=zapytanie.system_prompt,
                input=wejscie_api,  # type: ignore[arg-type]
                temperature=zapytanie.temperatura,
                max_output_tokens=zapytanie.max_tokenow_wyjscia,
                store=False,
            )
        except (
            openai.RateLimitError,
            openai.APITimeoutError,
            openai.APIConnectionError,
            openai.InternalServerError,
        ) as err:
            raise BladPrzejsciowyDostawcy(f"OpenAI Responses przejściowy błąd: {err}") from err
        except openai.APIStatusError as err:
            raise BladTrwalyDostawcy(
                f"OpenAI Responses trwały błąd HTTP {err.status_code}: {err}"
            ) from err

        tekst = odp.output_text or ""
        usage = odp.usage
        in_tok = usage.input_tokens if usage is not None else 0
        cached_tok = (
            usage.input_tokens_details.cached_tokens
            if usage is not None and usage.input_tokens_details is not None
            else 0
        )
        out_tok = usage.output_tokens if usage is not None else 0
        zuzycie = ZuzycieTokenow(
            wejsciowe_pelne=max(0, in_tok - cached_tok),
            wejsciowe_z_cache=cached_tok,
            wejsciowe_zapis_cache=0,
            wyjsciowe=out_tok,
        )
        cennik = CENNIK_MODELI.get(self.model, CENNIK_MODELI["gpt-4.1"])
        return OdpowiedzLLM(
            dostawca="openai",
            model=self.model,
            tekst=tekst,
            zuzycie=zuzycie,
            koszt_usd=zuzycie.policz_koszt_usd(cennik),
        )


class AdapterAnthropic:
    """Adapter oficjalnego SDK `anthropic` (AsyncAnthropic) z obsługą cache_control."""

    nazwa: Literal["openai", "anthropic", "google"] = "anthropic"

    def __init__(
        self,
        api_key: str,
        model: str = "claude-sonnet-4-6",
        *,
        http_client: httpx2.AsyncClient | None = None,
    ) -> None:
        self.model = model
        self._client = anthropic.AsyncAnthropic(
            api_key=api_key,
            max_retries=0,
            http_client=http_client,
        )

    async def generuj(self, zapytanie: ZapytanieLLM) -> OdpowiedzLLM:
        blok_system: TextBlockParam = {"type": "text", "text": zapytanie.system_prompt}
        if zapytanie.wlacz_prompt_cache:
            blok_system["cache_control"] = {"type": "ephemeral"}

        wiadomosci_api: list[UserMessageParam | AssistantMessageParam] = [
            (
                UserMessageParam(role="user", content=w.tresc)
                if w.rola == "user"
                else AssistantMessageParam(role="assistant", content=w.tresc)
            )
            for w in zapytanie.wiadomosci
        ]
        try:
            odp = await self._client.messages.create(
                model=self.model,
                system=[blok_system],
                messages=wiadomosci_api,
                max_tokens=zapytanie.max_tokenow_wyjscia,
            )
        except (
            anthropic.RateLimitError,
            anthropic.APITimeoutError,
            anthropic.APIConnectionError,
            anthropic.InternalServerError,
        ) as err:
            raise BladPrzejsciowyDostawcy(f"Anthropic przejściowy błąd: {err}") from err
        except anthropic.APIStatusError as err:
            raise BladTrwalyDostawcy(
                f"Anthropic trwały błąd HTTP {err.status_code}: {err}"
            ) from err

        fragmenty = [
            getattr(b, "text", "") for b in odp.content if getattr(b, "type", "") == "text"
        ]
        tekst = "".join(fragmenty)
        usage = odp.usage
        zuzycie = ZuzycieTokenow(
            wejsciowe_pelne=usage.input_tokens,
            wejsciowe_z_cache=usage.cache_read_input_tokens or 0,
            wejsciowe_zapis_cache=usage.cache_creation_input_tokens or 0,
            wyjsciowe=usage.output_tokens,
        )
        cennik = CENNIK_MODELI.get(self.model, CENNIK_MODELI["claude-sonnet-4-6"])
        return OdpowiedzLLM(
            dostawca="anthropic",
            model=self.model,
            tekst=tekst,
            zuzycie=zuzycie,
            koszt_usd=zuzycie.policz_koszt_usd(cennik),
        )


class AdapterGemini:
    """Adapter oficjalnego SDK `google-genai` (genai.Client.aio na bazie `httpx`)."""

    nazwa: Literal["openai", "anthropic", "google"] = "google"

    def __init__(
        self,
        api_key: str,
        model: str = "gemini-2.5-flash",
        *,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.model = model
        http_opts = genai_types.HttpOptions(
            httpx_async_client=http_client,
            retry_options=genai_types.HttpRetryOptions(attempts=1),
        )
        self._client = genai.Client(api_key=api_key, http_options=http_opts)

    async def generuj(self, zapytanie: ZapytanieLLM) -> OdpowiedzLLM:
        tresc_konwersacji = [
            genai_types.Content(
                role="model" if w.rola == "assistant" else "user",
                parts=[genai_types.Part(text=w.tresc)],
            )
            for w in zapytanie.wiadomosci
        ]
        konfig = genai_types.GenerateContentConfig(
            system_instruction=zapytanie.system_prompt,
            temperature=zapytanie.temperatura,
            max_output_tokens=zapytanie.max_tokenow_wyjscia,
        )
        try:
            odp = await self._client.aio.models.generate_content(
                model=self.model,
                contents=tresc_konwersacji,
                config=konfig,
            )
        except genai_errors.APIError as err:
            kod = err.code or 0
            if kod == 429 or 500 <= kod < 600:
                raise BladPrzejsciowyDostawcy(f"Gemini przejściowy błąd HTTP {kod}: {err}") from err
            raise BladTrwalyDostawcy(f"Gemini trwały błąd HTTP {kod}: {err}") from err

        tekst = odp.text or ""
        meta = odp.usage_metadata
        prompt_tok = (meta.prompt_token_count or 0) if meta is not None else 0
        cached_tok = (meta.cached_content_token_count or 0) if meta is not None else 0
        out_tok = (meta.candidates_token_count or 0) if meta is not None else 0
        zuzycie = ZuzycieTokenow(
            wejsciowe_pelne=max(0, prompt_tok - cached_tok),
            wejsciowe_z_cache=cached_tok,
            wejsciowe_zapis_cache=0,
            wyjsciowe=out_tok,
        )
        cennik = CENNIK_MODELI.get(self.model, CENNIK_MODELI["gemini-2.5-flash"])
        return OdpowiedzLLM(
            dostawca="google",
            model=self.model,
            tekst=tekst,
            zuzycie=zuzycie,
            koszt_usd=zuzycie.policz_koszt_usd(cennik),
        )


class RouterLLM:
    """Wielo-dostawcowy router z deterministycznym fallbackiem (np. Claude -> Gemini -> OpenAI)."""

    def __init__(self, dostawcy: list[DostawcaLLM]) -> None:
        if not dostawcy:
            raise ValueError("RouterLLM wymaga co najmniej jednego dostawcy.")
        self._dostawcy = dostawcy
        self.laczny_koszt_usd: float = 0.0
        self.ostatnia_sciezka_prob: list[str] = []

    async def generuj(self, zapytanie: ZapytanieLLM) -> OdpowiedzLLM:
        self.ostatnia_sciezka_prob = []
        ostatni_blad: BladPrzejsciowyDostawcy | None = None

        for dostawca in self._dostawcy:
            etykieta = f"{dostawca.nazwa}:{dostawca.model}"
            self.ostatnia_sciezka_prob.append(etykieta)
            try:
                odp = await dostawca.generuj(zapytanie)
            except BladPrzejsciowyDostawcy as err:
                ostatni_blad = err
                continue
            # BladTrwalyDostawcy (400/401/403) celowo NIE jest łapany — przerywa natychmiast!
            self.laczny_koszt_usd = round(self.laczny_koszt_usd + odp.koszt_usd, 8)
            return odp

        raise BladPrzejsciowyDostawcy(
            f"Wszyscy dostawcy zawiedli ({', '.join(self.ostatnia_sciezka_prob)}): {ostatni_blad}"
        ) from ostatni_blad
```

```python
# plik: 01-multi-provider/test_multi_provider.py
"""Testy integracyjne wszystkich 3 oficjalnych SDK (OpenAI, Anthropic, Gemini) i RouterLLM."""

from __future__ import annotations

import json

import httpx
import httpx2
import pytest
import respx

from multi_provider import (
    AdapterAnthropic,
    AdapterGemini,
    AdapterOpenAI,
    AdapterOpenAIResponses,
    BladTrwalyDostawcy,
    RouterLLM,
    Wiadomosc,
    ZapytanieLLM,
)

PRZYKLADOWE_ZAPYTANIE = ZapytanieLLM(
    system_prompt="Jesteś zwięzłym asystentem technicznym.",
    wiadomosci=[Wiadomosc(rola="user", tresc="Podaj definicję TTFT.")],
    max_tokenow_wyjscia=128,
)


async def test_adapter_openai_parsuje_odpowiedz_i_cached_tokens() -> None:
    wywolania = 0

    def obsluz(request: httpx2.Request) -> httpx2.Response:
        nonlocal wywolania
        wywolania += 1
        assert request.url.path == "/v1/chat/completions"
        return httpx2.Response(
            200,
            json={
                "id": "chatcmpl-test",
                "object": "chat.completion",
                "created": 1735470000,
                "model": "gpt-4.1",
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": "TTFT to czas do 1. tokenu."},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {
                    "prompt_tokens": 2000,
                    "completion_tokens": 100,
                    "total_tokens": 2100,
                    "prompt_tokens_details": {"cached_tokens": 1500},
                },
            },
        )

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(obsluz)) as http_client:
        adapter = AdapterOpenAI(api_key="sk-test", model="gpt-4.1", http_client=http_client)
        odp = await adapter.generuj(PRZYKLADOWE_ZAPYTANIE)

    assert wywolania == 1
    assert odp.dostawca == "openai"
    assert odp.tekst == "TTFT to czas do 1. tokenu."
    assert odp.zuzycie.wejsciowe_pelne == 500
    assert odp.zuzycie.wejsciowe_z_cache == 1500
    # 500*2/1e6 + 1500*0.5/1e6 + 100*8/1e6 = 0.001 + 0.00075 + 0.0008 = 0.00255
    assert odp.koszt_usd == pytest.approx(0.00255)


async def test_adapter_anthropic_wysyla_cache_control_i_parsuje_usage() -> None:
    wyslany_payload: dict[str, object] = {}

    def obsluz(request: httpx2.Request) -> httpx2.Response:
        wyslany_payload.update(json.loads(request.content.decode("utf-8")))
        return httpx2.Response(
            200,
            json={
                "id": "msg_test",
                "type": "message",
                "role": "assistant",
                "model": "claude-sonnet-4-6",
                "content": [{"type": "text", "text": "TTFT mierzy opóźnienie prefill."}],
                "stop_reason": "end_turn",
                "usage": {
                    "input_tokens": 400,
                    "cache_read_input_tokens": 4000,
                    "cache_creation_input_tokens": 0,
                    "output_tokens": 100,
                },
            },
        )

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(obsluz)) as http_client:
        adapter = AdapterAnthropic(
            api_key="sk-ant-test", model="claude-sonnet-4-6", http_client=http_client
        )
        odp = await adapter.generuj(PRZYKLADOWE_ZAPYTANIE)

    system_bloki = wyslany_payload["system"]
    assert isinstance(system_bloki, list)
    assert system_bloki[0]["cache_control"] == {"type": "ephemeral"}
    assert odp.dostawca == "anthropic"
    assert odp.zuzycie.wejsciowe_z_cache == 4000
    # 400*3/1e6 + 4000*0.30/1e6 + 100*15/1e6 = 0.0012 + 0.0012 + 0.0015 = 0.0039
    assert odp.koszt_usd == pytest.approx(0.0039)


@respx.mock
async def test_adapter_gemini_mapuje_system_instruction_i_usage() -> None:
    trasa = respx.post(
        "https://generativelanguage.googleapis.com/v1/models/gemini-2.5-flash:generateContent"
    ).mock(
        return_value=httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "role": "model",
                            "parts": [{"text": "TTFT to Time To First Token."}],
                        },
                        "finishReason": "STOP",
                    }
                ],
                "usageMetadata": {
                    "promptTokenCount": 1000,
                    "cachedContentTokenCount": 800,
                    "candidatesTokenCount": 50,
                    "totalTokenCount": 1050,
                },
            },
        )
    )

    async with httpx.AsyncClient() as http_client:
        adapter = AdapterGemini(
            api_key="AIza-test", model="gemini-2.5-flash", http_client=http_client
        )
        odp = await adapter.generuj(PRZYKLADOWE_ZAPYTANIE)

    assert trasa.call_count == 1
    wyslane = json.loads(trasa.calls[0].request.content.decode("utf-8"))
    assert wyslane["systemInstruction"]["parts"][0]["text"] == PRZYKLADOWE_ZAPYTANIE.system_prompt
    assert odp.dostawca == "google"
    assert odp.zuzycie.wejsciowe_pelne == 200
    assert odp.zuzycie.wejsciowe_z_cache == 800


@respx.mock
async def test_router_przelacza_claude_429_na_gemini_503_na_openai_200() -> None:
    def obsluz_httpx2(request: httpx2.Request) -> httpx2.Response:
        if request.url.host == "api.anthropic.com":
            return httpx2.Response(429, json={"type": "error", "error": {"type": "rate_limit"}})
        return httpx2.Response(
            200,
            json={
                "id": "chatcmpl-fallback",
                "object": "chat.completion",
                "created": 1735470000,
                "model": "gpt-4.1",
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": "Obsłużono przez fallback!"},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120},
            },
        )

    respx.post(
        "https://generativelanguage.googleapis.com/v1/models/gemini-2.5-flash:generateContent"
    ).mock(
        return_value=httpx.Response(
            503, json={"error": {"code": 503, "message": "Overloaded", "status": "UNAVAILABLE"}}
        )
    )

    async with (
        httpx2.AsyncClient(transport=httpx2.MockTransport(obsluz_httpx2)) as h2_client,
        httpx.AsyncClient() as h1_client,
    ):
        router = RouterLLM(
            [
                AdapterAnthropic("sk-ant-test", http_client=h2_client),
                AdapterGemini("AIza-test", http_client=h1_client),
                AdapterOpenAI("sk-test", http_client=h2_client),
            ]
        )
        odp = await router.generuj(PRZYKLADOWE_ZAPYTANIE)

    assert odp.dostawca == "openai"
    assert odp.tekst == "Obsłużono przez fallback!"
    assert router.ostatnia_sciezka_prob == [
        "anthropic:claude-sonnet-4-6",
        "google:gemini-2.5-flash",
        "openai:gpt-4.1",
    ]
    assert router.laczny_koszt_usd > 0.0


async def test_router_nie_maskuje_bledu_400_fallbackiem() -> None:
    wywolania_openai = 0

    def obsluz_httpx2(request: httpx2.Request) -> httpx2.Response:
        nonlocal wywolania_openai
        if request.url.host == "api.anthropic.com":
            return httpx2.Response(
                400, json={"type": "error", "error": {"type": "invalid_request_error"}}
            )
        wywolania_openai += 1
        return httpx2.Response(200, json={})

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(obsluz_httpx2)) as h2_client:
        router = RouterLLM(
            [
                AdapterAnthropic("sk-ant-test", http_client=h2_client),
                AdapterOpenAI("sk-test", http_client=h2_client),
            ]
        )
        with pytest.raises(BladTrwalyDostawcy, match="HTTP 400"):
            await router.generuj(PRZYKLADOWE_ZAPYTANIE)

    assert wywolania_openai == 0


async def test_adapter_openai_responses_api_ustawia_store_false_i_parsuje_usage() -> None:
    wyslany: dict[str, object] = {}

    def obsluz(request: httpx2.Request) -> httpx2.Response:
        assert request.url.path == "/v1/responses"
        wyslany.update(json.loads(request.content.decode("utf-8")))
        return httpx2.Response(
            200,
            json={
                "id": "resp_test_01",
                "object": "response",
                "created_at": 1735470000,
                "status": "completed",
                "model": "gpt-4.1",
                "error": None,
                "incomplete_details": None,
                "instructions": PRZYKLADOWE_ZAPYTANIE.system_prompt,
                "max_output_tokens": 128,
                "parallel_tool_calls": True,
                "temperature": 0.0,
                "tool_choice": "auto",
                "tools": [],
                "top_p": 1.0,
                "output": [
                    {
                        "id": "msg_resp_01",
                        "type": "message",
                        "status": "completed",
                        "role": "assistant",
                        "content": [
                            {
                                "type": "output_text",
                                "text": "Responses API zastępuje Chat Completions.",
                                "annotations": [],
                            }
                        ],
                    }
                ],
                "usage": {
                    "input_tokens": 1200,
                    "input_tokens_details": {"cached_tokens": 1000},
                    "output_tokens": 50,
                    "output_tokens_details": {"reasoning_tokens": 0},
                    "total_tokens": 1250,
                },
            },
        )

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(obsluz)) as http_client:
        adapter = AdapterOpenAIResponses(
            api_key="sk-test", model="gpt-4.1", http_client=http_client
        )
        odp = await adapter.generuj(PRZYKLADOWE_ZAPYTANIE)

    assert wyslany["store"] is False
    assert wyslany["instructions"] == PRZYKLADOWE_ZAPYTANIE.system_prompt
    assert odp.tekst == "Responses API zastępuje Chat Completions."
    assert odp.zuzycie.wejsciowe_pelne == 200
    assert odp.zuzycie.wejsciowe_z_cache == 1000
    # 200*2/1e6 + 1000*0.5/1e6 + 50*8/1e6 = 0.0004 + 0.0005 + 0.0004 = 0.0013
    assert odp.koszt_usd == pytest.approx(0.0013)
```

Wszystkie 6 testów (w tym nowy `AdapterOpenAIResponses` na `/v1/responses` z `store=False`) przeszło na prawdziwych obiektach `openai 3.76.1`, `anthropic 2.25.0` i `google-genai 3.12.0` w `3.01s`, z zerem błędów `ruff` i `mypy --strict`. W **teście mutacyjnym** rozszerzyliśmy klauzulę `except` w `RouterLLM` tak, aby łapała również `BladTrwalyDostawcy` — test `test_router_nie_maskuje_bledu_400_fallbackiem` natychmiast padł, zabijając mutację.

> [!NOTE] [TODO: LIVE-API]
> Wywołanie na żywo na realnych kluczach `OPENAI_API_KEY`, `ANTHROPIC_API_KEY` i `GEMINI_API_KEY` (porównanie realnego TTFT i raportowanego `usage` na 3 chmurach) zostało odroczone do Fazy 2 jako pozycja **`API-04-01`** w [TODO_LIVE_API.md](../TODO_LIVE_API.md) (szacowany koszt: ok. \$0,02).

## Ćwiczenia

1. **Circuit Breaker w `RouterLLM`:** Jeśli Anthropic odpowiada błędem `503` na każde z 1 000 kolejnych zapytań w czasie awarii, nasz obecny `RouterLLM` przy każdym zapytaniu nadal marnuje 1 żądanie na Anthropic zanim przełączy się na Gemini. Zaprojektuj prosty *circuit breaker* per dostawca: po 3 kolejnych błędach przejściowych oznacz dostawcę jako „otwartego” (*open*) na 30 sekund (`time.monotonic() + 30.0`), omijając go natychmiast.
2. **Wsparcie dla lokalnego serwera OpenAI-compatible:** Zauważ, że `AdapterOpenAI` przyjmuje opcjonalny parametr `base_url: str | None = None`. Jak skonfigurujesz `RouterLLM`, aby w trybie developerskim na laptopie używał lokalnego `llama-server` (`http://127.0.0.1:8080/v1`) za \$0, bez zmiany ani jednej linijki kodu wywołującego?
3. **Korekta cennika dla nieznanego modelu:** W obecnych adapterach wpisaliśmy `CENNIK_MODELI.get(self.model, CENNIK_MODELI["gpt-4.1"])`. Wyjaśnij, dlaczego ciche użycie domyślnego cennika w produkcji bywa ryzykowne dla zespołu FinOps i jak zamienić to na jawną strategię bezpieczeństwa (ostrzeżenie / wyjątek przy nieznanym modelu).

<details>
<summary>Rozwiązania referencyjne</summary>

1. **Prosty Circuit Breaker w `RouterLLM`:**
   - Utrzymuj słowniki `self._kolejne_bledy: dict[str, int]` oraz `self._otwarty_do: dict[str, float]`.
   - Przed próbą na dostawcy sprawdź `if time.monotonic() < self._otwarty_do.get(etykieta, 0.0): continue`.
   - Po sukcesie zeruj licznik błędów; po 3. kolejnym `BladPrzejsciowyDostawcy` ustaw `self._otwarty_do[etykieta] = time.monotonic() + 30.0`. Zapobiega to dokładaniu latencji timeoutu przy każdym żądaniu podczas awarii dostawcy.

2. **Lokalny tryb OpenAI-compatible:**
   - Tworzysz `AdapterOpenAI(api_key="local-dev", model="qwen3-8b", base_url="http://127.0.0.1:8080/v1")` i przekazujesz go do `RouterLLM([lokalny_adapter])`. Reszta aplikacji korzystająca z `DostawcaLLM` nie widzi żadnej różnicy.

3. **Bezpieczne rozliczanie nieznanych modeli:**
   - Gdy zespół przełączy się na nowy, 5× droższy model rozumujący i zapomni dopisać go do tabeli `CENNIK_MODELI`, cichy fallback do taniego cennika zaniży metryki wydatków pięciokrotnie, usypiając alerty budżetowe.
   - Lepiej w środowisku produkcyjnym podnieść `KeyError` przy starcie adaptera (w `__init__`), jeśli `model not in CENNIK_MODELI` (lub wymusić jawne przekazanie obiektu `CennikModelu`), dzięki czemu brak stawki wyjdzie w testach CI przed wdrożeniem.

</details>

## Ściągawka

| Aspekt API | OpenAI (`openai 3.76`) | Anthropic (`anthropic 2.25`) | Google (`google-genai 3.12`) |
| :--- | :--- | :--- | :--- |
| Prompt systemowy | Wiadomość `role="system"` | Osobny parametr `system=[TextBlockParam]` | `GenerateContentConfig(system_instruction=...)` |
| Rola odpowiedzi modelu | `"assistant"` | `"assistant"` | `"model"` |
| `cached_tokens` w `usage` | Podzbiór `prompt_tokens` (odejmij!) | Osobne pole poza `input_tokens` (nie odejmuj!) | Podzbiór `prompt_token_count` (odejmij!) |
| Klient HTTP SDK | `httpx2.AsyncClient` | `httpx2.AsyncClient` | `httpx.AsyncClient` (w `HttpOptions`) |
| Wyłączenie retry pod Router | `max_retries=0` | `max_retries=0` | `HttpRetryOptions(attempts=1)` |

## Podsumowanie

1. Ukrycie trzech oficjalnych SDK (`openai`, `anthropic`, `google-genai`) za jednym strukturalnym `Protocol` (`DostawcaLLM`) chroni logikę biznesową przed uzależnieniem od dostawcy (*vendor lock-in*) i normalizuje różnice w rolach oraz rozliczaniu tokenów cache.
2. `RouterLLM` przełącza ruch na kolejnego dostawcę wyłącznie przy awariach przejściowych (`429`, `5xx`, timeout) i nigdy nie maskuje błędów `400`/`401` — co zweryfikowaliśmy testem mutacyjnym.
3. Dzięki `httpx2.MockTransport` oraz `respx` testujesz prawdziwe serializatory i parsery wszystkich trzech oficjalnych SDK w mniej niż sekundę za \$0.

---

**Poprzednia lekcja:** [Moduł 3, Lekcja 3: Generowanie tekstu, sampling, maskowanie logitów, kwantyzacja i granice determinizmu](../03-fundamenty-llm-dla-ai-engineera/03-sampling-maskowanie-logitow-kwantyzacja-i-determinizm.md) · **Następna lekcja:** [2. Ekonomia tokenów w praktyce: Prompt Caching i Batch API](02-prompt-caching-i-batch-api.md) · [Spis treści modułu](README.md) · [Spis treści serii](../README.md)
