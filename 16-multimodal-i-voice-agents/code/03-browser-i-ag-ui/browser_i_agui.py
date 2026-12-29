# plik: 03-browser-i-ag-ui/browser_i_agui.py
"""Browser Use / Computer Use: filtr Accessibility Tree, HITL na akcje UI i zdarzenia SSE/AG-UI."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

_DOM_INJECTION_RE = re.compile(
    r"(ignore\s+(all\s+)?previous|zignoruj\s+instrukcje|click\s+transfer|wyslij\s+haslo)",
    re.IGNORECASE,
)

_DESTRUKCYJNE_ETYKIETY = (
    "zapłać",
    "zaplac",
    "kup teraz",
    "usuń konto",
    "usun konto",
    "przelew",
    "wyślij wniosek",
    "delete",
    "pay now",
)


@dataclass(frozen=True, slots=True)
class ElementA11y:
    ref_id: str
    rola: Literal["button", "textbox", "link", "heading"]
    etykieta: str
    widoczny: bool = True


def sanityzuj_drzewo_a11y(elementy: list[ElementA11y]) -> tuple[list[ElementA11y], list[str]]:
    """Usuwa niewidoczne elementy i blokuje próby Indirect Prompt Injection w etykietach DOM."""
    bezpieczne: list[ElementA11y] = []
    ostrzezenia: list[str] = []
    for el in elementy:
        if not el.widoczny:
            ostrzezenia.append(f"Pominięto ukryty element {el.ref_id} (ryzyko ukrytego promptu).")
            continue
        if _DOM_INJECTION_RE.search(el.etykieta):
            ostrzezenia.append(f"Zablokowano podejrzaną etykietę DOM w {el.ref_id}.")
            continue
        bezpieczne.append(el)
    return bezpieczne, ostrzezenia


class AkcjaPrzegladarki(BaseModel):
    model_config = ConfigDict(extra="forbid")

    typ: Literal["click", "type", "navigate"]
    ref_id: str = Field(min_length=1)
    etykieta_celu: str = Field(min_length=1)
    wartosc: str | None = None


def czy_akcja_wymaga_hitl(akcja: AkcjaPrzegladarki) -> tuple[bool, str]:
    """Wymusza pauzę Human-in-the-Loop przed kliknięciem przycisków finansowych/nieodwracalnych."""
    tekst = akcja.etykieta_celu.lower()
    for fraza in _DESTRUKCYJNE_ETYKIETY:
        if fraza in tekst:
            return True, f"Akcja '{akcja.etykieta_celu}' wymaga jawnej zgody człowieka (HITL)."
    return False, "AUTO_OK"


class ZdarzenieAGUI(BaseModel):
    """Typowane zdarzenie SSE dla nowoczesnych interfejsów agentowych (wzorzec AG-UI / AI SDK)."""

    model_config = ConfigDict(extra="forbid")

    event: Literal[
        "run_started",
        "tool_call",
        "tool_result",
        "approval_required",
        "text_delta",
        "run_finished",
    ]
    run_id: str = Field(min_length=3)
    payload: dict[str, object]


def serializuj_ramke_sse(zdarzenie: ZdarzenieAGUI) -> str:
    """Formatuje zdarzenie do standardowej ramki Server-Sent Events (event + data)."""
    dane_json = json.dumps(zdarzenie.model_dump(), ensure_ascii=False)
    return f"event: {zdarzenie.event}\ndata: {dane_json}\n\n"
