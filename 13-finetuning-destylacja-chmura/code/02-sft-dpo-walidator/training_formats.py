# plik: 02-sft-dpo-walidator/training_formats.py
"""Walidator plików JSONL dla OpenAI SFT Fine-Tuning API oraz par preferencji DPO."""

from __future__ import annotations

import json
from typing import Literal

from pydantic import BaseModel, Field, model_validator


class WiadomoscSFT(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str = Field(min_length=1)


class WierszSFT(BaseModel):
    """Pojedynczy rekord rozmowy wymagany przez OpenAI Fine-Tuning API i TRL SFTTrainer."""

    messages: list[WiadomoscSFT] = Field(min_length=2)

    @model_validator(mode="after")
    def sprawdz_strukture_rozmowy(self) -> WierszSFT:
        if self.messages[-1].role != "assistant":
            raise ValueError("Ostatnia wiadomość w przykładzie SFT musi mieć rolę 'assistant'.")
        if not any(m.role == "user" for m in self.messages):
            raise ValueError("Przykład SFT musi zawierać co najmniej jedną wiadomość 'user'.")
        return self


class ParaDPO(BaseModel):
    """Pojedyncza para preferencji (prompt, chosen, rejected) do treningu DPO."""

    prompt: str = Field(min_length=5)
    chosen: str = Field(min_length=1)
    rejected: str = Field(min_length=1)

    @model_validator(mode="after")
    def sprawdz_roznice_par(self) -> ParaDPO:
        if self.chosen.strip() == self.rejected.strip():
            raise ValueError("Odpowiedzi 'chosen' i 'rejected' w parze DPO muszą się różnić.")
        return self


def zwaliduj_jsonl_sft(linie_jsonl: list[str]) -> tuple[list[WierszSFT], list[str]]:
    """Waliduje wszystkie linie zbioru SFT przed wysłaniem pliku na serwer treningowy."""
    poprawne: list[WierszSFT] = []
    bledy: list[str] = []
    for nr, linia in enumerate(linie_jsonl, start=1):
        if not linia.strip():
            continue
        try:
            poprawne.append(WierszSFT.model_validate_json(linia))
        except Exception as exc:
            bledy.append(f"Linia {nr}: {exc}")
    return poprawne, bledy


def zwaliduj_jsonl_dpo(linie_jsonl: list[str]) -> tuple[list[ParaDPO], list[str]]:
    """Waliduje pary preferencji DPO pod trening TRL / Modal / RunPod."""
    poprawne: list[ParaDPO] = []
    bledy: list[str] = []
    for nr, linia in enumerate(linie_jsonl, start=1):
        if not linia.strip():
            continue
        try:
            dane = json.loads(linia)
            poprawne.append(ParaDPO.model_validate(dane))
        except Exception as exc:
            bledy.append(f"Linia {nr}: {exc}")
    return poprawne, bledy
