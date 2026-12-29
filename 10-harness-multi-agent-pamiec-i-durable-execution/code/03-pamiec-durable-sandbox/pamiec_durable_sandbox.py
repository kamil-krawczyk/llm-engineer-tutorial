# plik: 03-pamiec-durable-sandbox/pamiec_durable_sandbox.py
"""Pamięć warstwowa (episodic + semantic), Durable Execution (dziennik kroków) i Docker Sandbox."""

from __future__ import annotations

import json
import sqlite3
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path


class PamiecWarstwowaSQLite:
    """Trwała pamięć semantyczna (fakty z wersjonowaniem i TTL) oraz epizodyczna."""

    def __init__(self, sciezka_db: Path) -> None:
        self._sciezka = sciezka_db
        with sqlite3.connect(self._sciezka) as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS fakty_semantyczne ("
                "user_id TEXT NOT NULL, klucz TEXT NOT NULL, wartosc TEXT NOT NULL, "
                "wersja INTEGER NOT NULL, wygasa_ts REAL NOT NULL, "
                "PRIMARY KEY (user_id, klucz))"
            )
            conn.execute(
                "CREATE TABLE IF NOT EXISTS epizody ("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT NOT NULL, "
                "zadanie TEXT NOT NULL, wniosek TEXT NOT NULL, sukces INTEGER NOT NULL)"
            )

    def zapisz_fakt(
        self,
        user_id: str,
        klucz: str,
        wartosc: str,
        *,
        ttl_s: float = 86_400.0,
        teraz_ts: float | None = None,
    ) -> int:
        ts = time.time() if teraz_ts is None else teraz_ts
        wygasa = ts + ttl_s
        with sqlite3.connect(self._sciezka) as conn:
            istniejacy = conn.execute(
                "SELECT wersja FROM fakty_semantyczne WHERE user_id = ? AND klucz = ?",
                (user_id, klucz),
            ).fetchone()
            nowa_wersja = int(istniejacy[0]) + 1 if istniejacy else 1
            conn.execute(
                "INSERT INTO fakty_semantyczne (user_id, klucz, wartosc, wersja, wygasa_ts) "
                "VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(user_id, klucz) DO UPDATE SET "
                "wartosc = excluded.wartosc, wersja = excluded.wersja, "
                "wygasa_ts = excluded.wygasa_ts",
                (user_id, klucz, wartosc, nowa_wersja, wygasa),
            )
        return nowa_wersja

    def pobierz_aktywne_fakty(
        self, user_id: str, *, teraz_ts: float | None = None
    ) -> dict[str, str]:
        ts = time.time() if teraz_ts is None else teraz_ts
        with sqlite3.connect(self._sciezka) as conn:
            wiersze = conn.execute(
                "SELECT klucz, wartosc FROM fakty_semantyczne "
                "WHERE user_id = ? AND wygasa_ts > ?",
                (user_id, ts),
            ).fetchall()
        return {str(k): str(v) for k, v in wiersze}

    def zapisz_epizod(self, user_id: str, zadanie: str, wniosek: str, *, sukces: bool) -> None:
        with sqlite3.connect(self._sciezka) as conn:
            conn.execute(
                "INSERT INTO epizody (user_id, zadanie, wniosek, sukces) VALUES (?, ?, ?, ?)",
                (user_id, zadanie, wniosek, 1 if sukces else 0),
            )

    def pobierz_epizody(self, user_id: str, *, limit: int = 5) -> list[tuple[str, str, bool]]:
        with sqlite3.connect(self._sciezka) as conn:
            wiersze = conn.execute(
                "SELECT zadanie, wniosek, sukces FROM epizody "
                "WHERE user_id = ? ORDER BY id DESC LIMIT ?",
                (user_id, limit),
            ).fetchall()
        return [(str(z), str(w), bool(s)) for z, w, s in wiersze]


class DziennikDurableExecution:
    """Mini-silnik Durable Execution (wzorzec Temporal): zapisuje wynik każdego kroku po ID.

    Po awarii lub restarcie procesu ukończone aktywności są odtwarzane z dziennika
    bez ponownego wywoływania płatnego LLM ani powtarzania efektów ubocznych!
    """

    def __init__(self, sciezka_db: Path) -> None:
        self._sciezka = sciezka_db
        with sqlite3.connect(self._sciezka) as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS kroki_workflow ("
                "workflow_id TEXT NOT NULL, krok_id TEXT NOT NULL, wynik_json TEXT NOT NULL, "
                "PRIMARY KEY (workflow_id, krok_id))"
            )

    def wykonaj_aktywnosc(
        self,
        workflow_id: str,
        krok_id: str,
        funkcja: Callable[[], dict[str, object]],
    ) -> dict[str, object]:
        with sqlite3.connect(self._sciezka) as conn:
            zapisany = conn.execute(
                "SELECT wynik_json FROM kroki_workflow WHERE workflow_id = ? AND krok_id = ?",
                (workflow_id, krok_id),
            ).fetchone()
            if zapisany is not None:
                dane: dict[str, object] = json.loads(str(zapisany[0]))
                return dane

        wynik = funkcja()
        with sqlite3.connect(self._sciezka) as conn:
            conn.execute(
                "INSERT INTO kroki_workflow (workflow_id, krok_id, wynik_json) VALUES (?, ?, ?)",
                (workflow_id, krok_id, json.dumps(wynik, ensure_ascii=False)),
            )
        return wynik


def naiwny_filtr_stringow_przepuszcza(kod: str) -> bool:
    """Demonstracja edukacyjna: DLACZEGO blacklista napisów w Pythonie NIE jest sandboxem."""
    zakazane = ("import socket", "from socket", "import subprocess", "import os")
    return not any(z in kod for z in zakazane)


@dataclass(frozen=True, slots=True)
class KonfiguracjaSandboxDocker:
    obraz: str = "python:3.12-slim"
    limit_pamieci: str = "128m"
    limit_cpu: str = "0.5"
    limit_pidow: int = 32


def zbuduj_polecenie_docker_sandbox(
    kod_pythona: str,
    konfig: KonfiguracjaSandboxDocker | None = None,
) -> list[str]:
    """Buduje bezpieczną komendę kontenera: brak sieci, read-only FS, brak uprawnień root i caps."""
    cfg = konfig or KonfiguracjaSandboxDocker()
    return [
        "docker",
        "run",
        "--rm",
        "--network=none",
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--user=65534:65534",
        f"--memory={cfg.limit_pamieci}",
        f"--cpus={cfg.limit_cpu}",
        f"--pids-limit={cfg.limit_pidow}",
        "--tmpfs=/tmp:rw,noexec,nosuid,size=16m",
        cfg.obraz,
        "python",
        "-I",
        "-c",
        kod_pythona,
    ]
