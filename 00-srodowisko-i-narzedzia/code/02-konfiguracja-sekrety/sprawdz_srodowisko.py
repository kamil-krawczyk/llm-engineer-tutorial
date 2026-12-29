# plik: 02-konfiguracja-sekrety/sprawdz_srodowisko.py
"""Skrypt diagnostyczny weryfikujący konfigurację bez ujawniania kluczy."""

from __future__ import annotations

import json
import sys

from config import AppSettings


def main() -> int:
    ustawienia = AppSettings()
    try:
        ustawienia.sprawdz_gotowosc_live()
    except RuntimeError as err:
        print(f"BŁĄD KONFIGURACJI: {err}", file=sys.stderr)
        return 1

    print(json.dumps(ustawienia.bezpieczny_raport(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
