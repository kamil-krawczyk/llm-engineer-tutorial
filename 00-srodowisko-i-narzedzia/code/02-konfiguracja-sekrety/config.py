# plik: 02-konfiguracja-sekrety/config.py
"""Typowana konfiguracja aplikacji LLM z ochroną sekretów (SecretStr)."""

from __future__ import annotations

from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class AppSettings(BaseSettings):
    """Centralna konfiguracja ładowana ze zmiennych środowiskowych i pliku .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Klucze API jako SecretStr — nigdy nie wypisywane jawnie w repr()/logach
    openai_api_key: SecretStr | None = None
    anthropic_api_key: SecretStr | None = None
    gemini_api_key: SecretStr | None = None

    # Lokalny fallback (OpenAI-compatible)
    local_openai_base_url: str = "http://127.0.0.1:8080/v1"

    # Twarde bezpieczniki FinOps i sieci
    llm_monthly_budget_usd: float = Field(default=20.0, gt=0.0, le=500.0)
    llm_request_timeout_seconds: float = Field(default=30.0, gt=1.0, le=300.0)
    llm_max_concurrent_requests: int = Field(default=5, ge=1, le=50)

    # Tryb uruchomienia: mock/local nie wymaga płatnych kluczy chmurowych
    llm_mode: Literal["mock", "local", "live"] = "mock"

    @field_validator("openai_api_key", "anthropic_api_key", "gemini_api_key", mode="before")
    @classmethod
    def puste_na_none(cls, wartosc: object) -> object:
        """Traktuje pusty string z `.env` (np. `OPENAI_API_KEY=`) jako brak klucza."""
        if isinstance(wartosc, str) and wartosc.strip() == "":
            return None
        return wartosc

    def aktywni_dostawcy(self) -> list[str]:
        """Zwraca listę dostawców, dla których skonfigurowano niepusty klucz API."""
        mapa = {
            "openai": self.openai_api_key,
            "anthropic": self.anthropic_api_key,
            "gemini": self.gemini_api_key,
        }
        return [nazwa for nazwa, sekret in mapa.items() if sekret is not None]

    def sprawdz_gotowosc_live(self) -> None:
        """W trybie `live` wymusza obecność co najmniej jednego klucza Frontier API."""
        if self.llm_mode == "live" and not self.aktywni_dostawcy():
            raise RuntimeError(
                "Tryb LLM_MODE=live wymaga ustawienia co najmniej jednego klucza: "
                "OPENAI_API_KEY, ANTHROPIC_API_KEY lub GEMINI_API_KEY."
            )

    def bezpieczny_raport(self) -> dict[str, object]:
        """Zwraca raport diagnostyczny bezpieczny do zapisu w logach (zero sekretów)."""
        return {
            "llm_mode": self.llm_mode,
            "aktywni_dostawcy": self.aktywni_dostawcy(),
            "budzet_miesieczny_usd": self.llm_monthly_budget_usd,
            "timeout_s": self.llm_request_timeout_seconds,
            "max_rownolegle": self.llm_max_concurrent_requests,
            "openai_ustawiony": self.openai_api_key is not None,
            "anthropic_ustawiony": self.anthropic_api_key is not None,
            "gemini_ustawiony": self.gemini_api_key is not None,
        }
