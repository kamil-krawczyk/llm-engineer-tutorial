# plik: 02-konfiguracja-sekrety/test_config.py
"""Testy bezpieczeństwa konfiguracji, maskowania sekretów i bezpieczników budżetu."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from config import AppSettings


def test_secret_str_nie_wycieka_w_repr_ani_raporcie(monkeypatch: pytest.MonkeyPatch) -> None:
    tajny_klucz = "sk-test-sekretny-klucz-1234567890"
    monkeypatch.setenv("OPENAI_API_KEY", tajny_klucz)
    monkeypatch.setenv("LLM_MODE", "live")

    ustawienia = AppSettings(_env_file=None)  # type: ignore[call-arg]
    tekst_repr = repr(ustawienia)
    raport_str = str(ustawienia.bezpieczny_raport())

    assert tajny_klucz not in tekst_repr
    assert tajny_klucz not in raport_str
    assert "**********" in tekst_repr
    assert ustawienia.aktywni_dostawcy() == ["openai"]
    assert ustawienia.openai_api_key is not None
    assert ustawienia.openai_api_key.get_secret_value() == tajny_klucz


def test_puste_klucze_z_env_sa_traktowane_jako_brak(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    env_file = tmp_path / ".env"
    env_file.write_text(
        "OPENAI_API_KEY=\nANTHROPIC_API_KEY=   \nLLM_MODE=live\n",
        encoding="utf-8",
    )

    ustawienia = AppSettings(_env_file=env_file)  # type: ignore[call-arg]
    assert ustawienia.aktywni_dostawcy() == []
    with pytest.raises(RuntimeError, match="Tryb LLM_MODE=live wymaga"):
        ustawienia.sprawdz_gotowosc_live()


def test_odrzuca_niebezpieczny_budzet(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_MONTHLY_BUDGET_USD", "9999.0")
    with pytest.raises(ValidationError):
        AppSettings(_env_file=None)  # type: ignore[call-arg]

    monkeypatch.setenv("LLM_MONTHLY_BUDGET_USD", "-5.0")
    with pytest.raises(ValidationError):
        AppSettings(_env_file=None)  # type: ignore[call-arg]


def test_zmienna_os_nadpisuje_plik_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("LLM_MONTHLY_BUDGET_USD=15.0\n", encoding="utf-8")
    monkeypatch.setenv("LLM_MONTHLY_BUDGET_USD", "42.0")

    ustawienia = AppSettings(_env_file=env_file)  # type: ignore[call-arg]
    assert ustawienia.llm_monthly_budget_usd == pytest.approx(42.0)
