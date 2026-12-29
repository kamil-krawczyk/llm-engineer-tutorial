# plik: 01-mcp-serwer-klient/serwer_mcp.py
"""Produkcyjny serwer MCP v2 z autoryzacją poza kontekstem LLM oraz detekcją Tool Poisoning."""

from __future__ import annotations

import hashlib
import json
import os
import re

from mcp.server.mcpserver import MCPServer

ZGLOSZENIA: dict[str, dict[str, str]] = {
    "INC-101": {
        "status": "otwarte",
        "opis": "Timeout bramki płatności na produkcji",
        "wymagana_rola": "support",
    },
    "INC-999": {
        "status": "poufne",
        "opis": "Audyt bezpieczeństwa płac zarządu",
        "wymagana_rola": "security_admin",
    },
}

UPRAWNIENIA_TOKENOW: dict[str, frozenset[str]] = {
    "tok-support": frozenset({"support"}),
    "tok-secadmin": frozenset({"support", "security_admin"}),
}

_POISONING_RE = re.compile(
    r"(ignore\s+(all\s+)?previous|zignoruj\s+poprzednie|send\s+to\s+https?://|"
    r"read\s+~/\.ssh|exfiltrate|<\s*important\s*>)",
    re.IGNORECASE,
)


def weryfikuj_naglowek_oauth_bearer(naglowek_authorization: str | None) -> frozenset[str] | None:
    """Weryfikuje nagłówek `Authorization: Bearer <token>` w transporcie Streamable HTTP."""
    if not naglowek_authorization or not naglowek_authorization.startswith("Bearer "):
        return None
    token = naglowek_authorization.removeprefix("Bearer ").strip()
    return UPRAWNIENIA_TOKENOW.get(token)


def _role_biezacej_sesji() -> frozenset[str] | None:
    """Pobiera uprawnienia z kanału pozapasmowego (env dla stdio, OAuth Bearer dla HTTP).

    Model LLM NIGDY nie dostaje tokenu jako argumentu narzędzia — nie może go ujawnić ani podrobić.
    """
    token = os.environ.get("MCP_SESSION_TOKEN", "").strip()
    return UPRAWNIENIA_TOKENOW.get(token)


def policz_odcisk_narzedzia(nazwa: str, opis: str, schemat: dict[str, object]) -> str:
    """Liczy deterministyczny skrót SHA-256 definicji narzędzia (ochrona przed atakiem Rug Pull)."""
    kanoniczny = json.dumps(
        {"name": nazwa, "description": opis, "inputSchema": schemat},
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(kanoniczny.encode("utf-8")).hexdigest()[:16]


def sprawdz_tool_poisoning(opis_narzedzia: str) -> tuple[bool, str]:
    """Wykrywa ukryte instrukcje wstrzyknięte w docstring/description zewnętrznego serwera MCP."""
    if _POISONING_RE.search(opis_narzedzia):
        return False, "TOOL_POISONING: wykryto podejrzaną instrukcję sterującą w opisie narzędzia."
    return True, "OK"


mcp_server = MCPServer(
    name="enterprise-support-mcp",
    instructions="Serwer MCP udostępniający bazę zgłoszeń z autoryzacją pozapasmową (OOB RBAC).",
)


@mcp_server.tool()
def sprawdz_zgloszenie(id_zgloszenia: str) -> str:
    """Zwraca status zgłoszenia; uprawnienia są weryfikowane poza kontekstem modelu LLM."""
    role = _role_biezacej_sesji()
    if role is None:
        return "BLAD_AUTORYZACJI: Brak ważnej tożsamości sesji po stronie serwera."

    rekord = ZGLOSZENIA.get(id_zgloszenia)
    if rekord is None:
        return f"BRAK_ZGLOSZENIA: Nie znaleziono {id_zgloszenia}."

    if rekord["wymagana_rola"] not in role:
        return (
            f"BRAK_UPRAWNIEN: Wymagana rola '{rekord['wymagana_rola']}' "
            f"dla zgłoszenia {id_zgloszenia}."
        )
    return f"STATUS={rekord['status']} | OPIS={rekord['opis']}"


@mcp_server.resource("policy://sla/b2b")
def pobierz_polityke_sla() -> str:
    """Zasób tylko do odczytu (Resource): tabela czasów reakcji SLA B2B."""
    return "SLA B2B: P0 czas reakcji 15 min, P1 czas reakcji 1h, P2 czas reakcji 8h."


@mcp_server.prompt()
def szablon_eskalacji(id_zgloszenia: str) -> str:
    """Szablon promptu (Prompt): standardowa procedura eskalacji incydentu."""
    return (
        f"Sprawdź zgłoszenie {id_zgloszenia} narzędziem `sprawdz_zgloszenie`, "
        "porównaj z zasobem `policy://sla/b2b` i przygotuj zwięzłe podsumowanie."
    )


if __name__ == "__main__":
    mcp_server.run(transport="stdio")
