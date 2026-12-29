#!/usr/bin/env python3
"""Testy jednostkowe walidatora sprawdz_lekcje.py."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from sprawdz_lekcje import sprawdz_plik


class TestSprawdzLekcje(unittest.TestCase):
    def _utworz_poprawna_lekcje(self, tmp: Path) -> Path:
        code_dir = tmp / "code"
        code_dir.mkdir(parents=True, exist_ok=True)
        (code_dir / "demo.py").write_text("# plik: demo.py\nprint('ok')\n", encoding="utf-8")

        lekcja = tmp / "01-test.md"
        lekcja.write_text(
            "---\n"
            "id: test-01\n"
            "title: Lekcja testowa\n"
            "difficulty: Podstawowy\n"
            "section: Test\n"
            "prerequisites: []\n"
            "---\n\n"
            "# 1. Lekcja testowa\n\n"
            "## Informacje o module\n\nOpis.\n\n"
            "```python\n"
            "# plik: demo.py\n"
            "print('ok')\n"
            "```\n\n"
            "```mermaid\n"
            "flowchart LR\n"
            '    A["Klient"] --> B["API"]\n'
            "```\n\n"
            "> [!NOTE] [TODO: LIVE-API]\n"
            "> Ten tag jest jawnie dopuszczony w Fazie 1.\n\n"
            "## Ćwiczenia\n\n"
            "<details><summary>Rozwiązania referencyjne</summary>\n\nGotowe.\n\n</details>\n\n"
            "## Ściągawka\n\nTabela.\n\n"
            "## Podsumowanie\n\n1. Punkt.\n",
            encoding="utf-8",
        )
        return lekcja

    def test_poprawna_lekcja_przechodzi_bez_bledow(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            lekcja = self._utworz_poprawna_lekcje(tmp)
            bledy = sprawdz_plik(lekcja, tmp, {})
            self.assertEqual(bledy, [])

    def test_wykrywa_roznice_kodu_co_do_bajtu(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            lekcja = self._utworz_poprawna_lekcje(tmp)
            (tmp / "code" / "demo.py").write_text("# plik: demo.py\nprint('zmiana')\n", encoding="utf-8")
            bledy = sprawdz_plik(lekcja, tmp, {})
            self.assertTrue(any(b.kategoria == "kod" for b in bledy))

    def test_wykrywa_html_w_mermaid(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            lekcja = self._utworz_poprawna_lekcje(tmp)
            tresc = lekcja.read_text(encoding="utf-8").replace('A["Klient"]', 'A["Klient<br/>HTTP"]')
            lekcja.write_text(tresc, encoding="utf-8")
            bledy = sprawdz_plik(lekcja, tmp, {})
            self.assertTrue(any(b.kategoria == "mermaid" for b in bledy))

    def test_wykrywa_luzny_todo_ale_dopuszcza_todo_live_api(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            lekcja = self._utworz_poprawna_lekcje(tmp)
            tresc = lekcja.read_text(encoding="utf-8") + "\nDokończyć [TODO].\n"
            lekcja.write_text(tresc, encoding="utf-8")
            bledy = sprawdz_plik(lekcja, tmp, {})
            self.assertEqual(len(bledy), 1)
            self.assertEqual(bledy[0].kategoria, "znacznik")


if __name__ == "__main__":
    unittest.main()
