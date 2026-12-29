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
