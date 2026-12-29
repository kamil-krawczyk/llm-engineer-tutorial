---
id: llm-eng-00-01
title: Nowoczesny Python z uv, ruff i mypy
difficulty: Podstawowy
section: Część I — Wbudowany kurs: Produkcyjny Python dla AI / LLM Engineera
prerequisites: []
---

# 1. Nowoczesny Python z `uv`, `ruff` i `mypy`

## Informacje o module

- **Poziom trudności:** Podstawowy (dla programisty znającego Go, Dart lub inny język statycznie typowany).
- **Wymagania wstępne:** Brak znajomości Pythona. Zakładam, że znasz pracę w terminalu, podstawy Gita oraz pojęcia takie jak plik blokady zależności (`go.sum` / `pubspec.lock`), linter i kontrola typów. Nie musisz znać `pip`, `conda`, `poetry` ani historii pakowania w Pythonie.
- **Cele nauki:** Po tej lekcji potrafisz:
  1. Wyjaśnić, czym fizycznie jest wirtualne środowisko `.venv`, jak działa rozwiązywanie zależności i cache w `uv` oraz dlaczego nie należy używać globalnego `pip`.
  2. Zbudować powtarzalny projekt Pythona z `pyproject.toml` i `uv.lock`, w którym `uv run` izoluje interpreter i biblioteki bez ręcznej aktywacji środowiska.
  3. Skonfigurować `ruff` oraz `mypy --strict` tak, aby łapały błędy typów, nieposortowane importy i martwe gałęzie jeszcze przed uruchomieniem kodu — a jednocześnie wiedzieć, jakich błędów `mypy` **nie** zatrzyma w czasie wykonania.
  4. Udowodnić skuteczność testów jednostkowych za pomocą testu mutacyjnego.

---

Przechodząc z Go albo Darta do ekosystemu AI w Pythonie, bardzo szybko zderzasz się z pierwszym szokiem kulturowym: nie istnieje jeden wbudowany zestaw narzędzi jak `go build`, `go test`, `gofmt` i `go vet`. W starszych poradnikach AI znajdziesz instrukcje każące zainstalować `conda`, utworzyć środowisko przez `python -m venv`, potem ręcznie wywołać `source .venv/bin/activate`, uruchomić `pip install -r requirements.txt`, a na końcu osobno zainstalować `black`, `isort`, `flake8` i `mypy`. W praktyce produkcyjnej taki zestaw psuje się na każdym kroku: brak deterministycznego pliku blokady sprawia, że w poniedziałek CI instaluje inną wersję podzależności `pydantic` niż w piątek na laptopie, a rozwiązywanie drzewa kilkudziesięciu paczek ML przez `pip` trwa kilka minut.

W tej lekcji zbudujemy nowoczesny, jednolity warsztat pracy w Pythonie oparty na trzech narzędziach napisanych w Rust i Pythonie, które stały się de facto standardem w zespołach AI Engineeringu: `uv`, `ruff` oraz `mypy` w trybie `strict`. Najpierw rozbierzemy na czynniki pierwsze to, jak te narzędzia działają pod spodem na poziomie systemu plików, drzewa składniowego i ścieżek importu, policzymy realny koszt czasu w potoku CI, a potem uruchomimy i celowo zepsujemy pierwszy projekt z katalogu `code/01-warsztat-jakosci/`.

## 1. Dlaczego `uv` zastąpił `pip`, `venv` i `poetry`

Żeby zrozumieć, jaki problem rozwiązuje `uv`, musisz najpierw zobaczyć, jak sam interpreter Pythona szuka bibliotek podczas instrukcji `import`. Kiedy wykonujesz w kodzie `import pydantic`, CPython nie zagląda do żadnego pliku projektu obok pliku źródłowego. Przeszukuje kolejno listę katalogów zapisaną w zmiennej `sys.path`: najpierw katalog uruchomionego skryptu, potem katalog biblioteki standardowej interpretera, a na końcu katalog `site-packages`. Jeśli zainstalujesz biblioteki globalnie w systemie, wszystkie Twoje projekty dzielą jeden katalog `site-packages`. Gdy projekt A wymaga `openai==1.60.0` (który zależy od starszego `httpx`), a projekt B potrzebuje nowszej wersji `pydantic-ai` wymagającej nowszego `httpx`, globalna instalacja nadpisuje wspólną bibliotekę i cicho psuje pierwszy projekt.

Rozwiązaniem na poziomie interpretera jest **wirtualne środowisko** (ang. *virtual environment*, katalog `.venv`). Wbrew swojej nazwie nie jest to żadna maszyna wirtualna ani kontener. Fizycznie `.venv` to zwykły katalog zawierający trzy elementy: symboliczne łącze (symlink) do binarnego pliku interpretera Pythona w `.venv/bin/python`, plik tekstowy `.venv/pyvenv.cfg` wskazujący ścieżkę do bazowej instalacji Pythona oraz prywatny katalog `.venv/lib/python3.12/site-packages/`. Gdy uruchamiasz `.venv/bin/python`, interpreter przy starcie wykrywa obecność pliku `pyvenv.cfg` poziom wyżej, rezygnuje z globalnego `site-packages` i dopisuje do `sys.path` wyłącznie lokalny katalog `.venv/lib/python3.12/site-packages/`. Cały narzut dyskowy pustego `.venv` to kilkanaście kilobajtów, a narzut czasowy przy starcie procesu jest zerowy.

```mermaid
flowchart LR
    P["pyproject.toml"] --> R["Resolver PubGrub w uv"]
    R --> L["uv.lock (deterministyczne hasze)"]
    L --> C["Globalny cache uv"]
    C -->|"hardlink lub clonefile"| V[".venv/lib/python3.12/site-packages"]
    V --> I["uv run python / pytest / mypy"]
```

Problem zaczyna się wtedy, gdy tworzysz ten katalog i rozwiązujesz zależności starymi narzędziami. Klasyczny `pip` działa sekwencyjnie, pobiera metadane pakietów pojedynczo i często musi ściągać całe archiwa źródłowe, żeby odczytać ich zależności, a co gorsza — nie generuje uniwersalnego pliku blokady z sumami kontrolnymi dla różnych systemów operacyjnych (`linux/amd64` na serwerze CI oraz `darwin/arm64` na Twoim Macu). Z kolei `poetry` wprowadziło plik blokady, ale jego resolver napisany w czystym Pythonie potrafi liczyć drzewo zależności dużych pakietów AI (jak `langgraph`, `docling` czy `torch`) przez kilkadziesiąt sekund lub kilka minut.

`uv` (rozwijane przez zespół Astral w języku Rust) zastępuje w jednej binarce naraz `pip`, `venv`, `pip-tools`, `pyenv` i `poetry`. Pod spodem wykorzystuje trzy techniki, które bezpośrednio przekładają się na czas pracy:

1. **Algorytm rozwiązywania wersji PubGrub w Rust:** zamiast ślepego cofania się po drzewie zależności (*backtracking*), PubGrub uczy się z konfliktów i błyskawicznie odrzuca całe gałęzie niekompatybilnych wersji. Rozwiązanie 14–20 pakietów z cache zajmuje pojedyncze milisekundy.
2. **Równoległe pobieranie metadanych przez HTTP Range:** `uv` odczytuje wyłącznie centralny katalog archiwum `.whl` (końcówkę pliku ZIP) za pomocą zapytań `Range`, zamiast ściągać dziesiątki megabajtów paczki tylko po to, by sprawdzić plik `METADATA`.
3. **Globalny cache z twardymi łączami (*hardlinks*) lub klonowaniem bloków (APFS `clonefile` na macOS):** każda pobrana wersja pakietu jest rozpakowywana dokładnie raz w katalogu cache użytkownika. Gdy tworzysz `.venv` w kolejnym projekcie — na przykład w każdym z 16 modułów naszego kursu — `uv` nie kopiuje megabajtów plików na dysk, lecz podpina istniejące bloki plików w ułamku sekundy.

Policzmy to konkretnie dla zespołu i potoku CI. Załóżmy, że masz 5-osobowy zespół AI Engineera, który robi 40 uruchomień CI dziennie (testy PR + evals), a środowisko projektu ma 80 paczek (`fastapi`, `pydantic-ai`, `langgraph`, `qdrant-client`, `numpy`, `pandas`). W klasycznym `pip install` na zimnym runnerze instalacja trwa średnio 75 sekund; przy 40 przebiegach dziennie i 22 dniach roboczych to $40 \times 22 \times 75\text{ s} = 66\thinspace 000\text{ s}$, czyli ponad **18 godzin miesięcznie** samego czekania na instalację paczek w CI. Przy `uv sync` z podpiętym cache ten sam krok spada do około 3–5 sekund, czyli ok. **1 godziny miesięcznie** — oszczędzasz kilkanaście godzin blokady na PR-ach i rachunku za minuty GitHub Actions. W naszym lokalnym uruchomieniu z tej lekcji `uv sync` zainstalował 12 paczek narzędziowych w **22 milisekundy**, a ponowne sprawdzenie spójności 14 paczek zajęło **3 milisekundy**.

Kiedy **nie** używać `uv` jako jedynego zarządcy? W środowiskach zamkniętych korporacyjnych bez dostępu do publicznego PyPI musisz skonfigurować prywatny indeks (`[[tool.uv.index]]`), a jeśli projekt wymaga nietypowych bibliotek binarnych C/CUDA kompilowanych spoza kół PyPI (np. specyficzne wersje bibliotek systemowych na klastrze HPC), obok `uv` nadal potrzebujesz kontenera Docker albo środowiska Nix takiego jak nasz plik `shell.nix`, który dostarcza deterministyczne binarki systemowe (`python3.12`, `sqlite`, `curl`, `uv`).

> **W produkcji:** Zawsze commituj plik `uv.lock` do repozytorium aplikacji (analogicznie do `go.sum` i `pubspec.lock`). W Dockerze i CI uruchamiaj instalację flagą `uv sync --frozen`, która przerwie budowanie z błędem, jeśli `pyproject.toml` rozjechał się z `uv.lock`, zamiast po cichu dociągać świeże, nieprzetestowane wersje bibliotek z internetu.

## 2. Anatomia `pyproject.toml` i deterministycznego `uv.lock`

Plik `pyproject.toml` (standard PEP 621) jest odpowiednikiem `go.mod` i `pubspec.yaml` w jednym pliku: opisuje metadane pakietu, wymaganą wersję interpretera, zależności produkcyjne, zależności deweloperskie oraz konfigurację narzędzi jakości (`ruff`, `mypy`, `pytest`). Dzięki temu zamiast pięciu osobnych plików konfiguracyjnych (`setup.py`, `requirements.txt`, `requirements-dev.txt`, `.flake8`, `mypy.ini`) utrzymujesz jedno źródło prawdy.

Kluczowym rozróżnieniem, które w projektach AI oszczędza setki megabajtów w obrazach Dockerowych, jest podział na `[project].dependencies` (zależności potrzebne aplikacji w produkcji) oraz `[dependency-groups].dev` (narzędzia potrzebne wyłącznie przy pisaniu kodu i uruchamianiu testów: `pytest`, `ruff`, `mypy`). Gdy budujesz produkcyjny kontener serwisu `FastAPI`, wywołujesz `uv sync --frozen --no-dev` i nie wrzucasz do obrazu produkcyjnego ani kompilatora typów, ani bibliotek testowych.

Przyjrzyjmy się plikowi `pyproject.toml` dla naszego pierwszego projektu z katalogu `code/01-warsztat-jakosci/`. Zwróć uwagę na sekcję `[tool.ruff.lint]` oraz `[tool.mypy]`: każde z tych ustawień włącza konkretną klasę ochrony, o której powiemy w kolejnej sekcji.

```toml
# plik: 01-warsztat-jakosci/pyproject.toml
[project]
name = "m00-warsztat-jakosci"
version = "0.1.0"
description = "Moduł 0, Lekcja 1: warsztat jakości kodu w Pythonie (uv, ruff, mypy, pytest)."
requires-python = ">=3.12"
dependencies = []

[dependency-groups]
dev = [
    "mypy>=1.14.0",
    "pytest>=8.3.0",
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
```

Dlaczego wpisujemy w `requires-python = ">=3.12"`, a w `shell.nix` przypinamy `Python 3.12.16`? Ponieważ w ekosystemie AI wiele bibliotek opiera się na rozszerzeniach binarnych w C i Rust (`pydantic-core`, `numpy`, `tiktoken`, `qdrant-client`). Najświeższe wydania Pythona (jak 3.14) często przez wiele miesięcy nie mają gotowych prekompilowanych paczek binarnych (*wheels*) dla części narzędzi ML, co zmusza instalator do lokalnej kompilacji z kodu źródłowego albo kończy się błędem. Python 3.12 ma pełne pokrycie gotowymi binarkami dla `darwin/arm64` i `linux/amd64`, a jednocześnie daje nowoczesną składnię typów (`list[str]`, `str | None`, `type Alias = ...`), o której będziesz uczyć się w Module 1.

Druga ważna sprawa to komenda `uv run`. Zamiast ręcznie aktywować środowisko (`source .venv/bin/activate`) i ryzykować, że zapomniałeś, z którego terminala wywołujesz `pytest`, piszesz po prostu `uv run pytest` albo `uv run python kalkulator_kosztu.py`. Pod spodem `uv run` sprawdza, czy `.venv` odpowiada plikowi `uv.lock`, w razie potrzeby błyskawicznie synchronizuje brakujące pakiety, a następnie uruchamia wskazany proces ze zmodyfikowanym `PATH` wskazującym na `.venv/bin`. Jeśli przełączysz się do innego katalogu projektu z własnym `pyproject.toml`, `uv run` automatycznie użyje właściwego dla niego `.venv`.

> **Pułapka:** Jeśli na tej samej maszynie masz zarówno Pythona z systemu (np. `/usr/bin/python3`), jak i Pythona z Nix albo Homebrew, nie wywołuj gołego polecenia `python3 skrypt.py` po instalacji paczek przez `uv`. Goły `python3` nie widzi katalogu `.venv` i rzuci `ModuleNotFoundError`. Zawsze uruchamiaj kod projektu przez `uv run python ...` lub `uv run pytest`.

## 3. Statyczna jakość kodu: `ruff` i `mypy` w trybie `strict`

Programiści Go i Darta często boją się Pythona z jednego słusznego powodu: „w języku dynamicznym literówka w nazwie pola albo przekazanie `None` zamiast `str` wybuchnie dopiero o trzeciej w nocy na produkcji”. To prawda — ale wyłącznie wtedy, gdy piszesz Pythona bez analizy statycznej. W profesjonalnym AI Engineeringu kod przechodzi przed uruchomieniem przez dwie szybkie bramki: `ruff` oraz `mypy`.

**`ruff`** jest linterem i formaterem napisanym w Rust, który parsuje kod źródłowy do abstrakcyjnego drzewa składniowego (AST) i w kilkanaście milisekund sprawdza reguły, które wcześniej wymagały czterech osobnych narzędzi (`flake8`, `isort`, `pyupgrade`, `flake8-bugbear`). W naszym `pyproject.toml` włączyliśmy sześć grup reguł:
- `E` i `F` — błędy składniowe, nieużywane zmienne i nieistniejące nazwy (odpowiednik podstawowego `go vet`),
- `I` — deterministyczne sortowanie importów (biblioteka standardowa → pakiety zewnętrzne → moduły własne),
- `UP` — pilnowanie nowoczesnej składni Pythona 3.12 (np. `str | None` zamiast przestarzałego `Optional[str]`),
- `B` (*bugbear*) — wykrywanie realnych pułapek semantycznych, takich jak mutowalny argument domyślny `def f(x=[])` czy gołe `except:`,
- `SIM` — upraszczanie zbędnie zagnieżdżonych warunków.

**`mypy`** z flagą `strict = true` robi dla Pythona coś bardzo bliskiego sprawdzaniu typów w `dart analyze` lub fazie type-checkingu kompilatora Go. Analizuje przepływ typów w całym projekcie bez wykonywania kodu: sprawdza, czy każda funkcja ma jawne typy argumentów i wartości zwracanej (`disallow_untyped_defs`), czy przed użyciem zmiennej typu `str | None` sprawdziłeś warunek `is not None`, czy nie przekazujesz `float` tam, gdzie funkcja oczekuje `int`, oraz czy jakaś gałąź kodu stała się nieosiągalna (`warn_unreachable = true`).

Tu kryje się jednak fundamentalna różnica względem Go i Darta, którą musisz zapamiętać raz na zawsze: **adnotacje typów w Pythonie są całkowicie ignorowane przez interpreter w czasie wykonania**. Kompilator Go nie wygeneruje binarki, jeśli przekażesz `string` zamiast `int`. CPython natomiast w czasie uruchomienia bez mrugnięcia okiem wykona funkcję zadeklarowaną jako `def policz(n: int) -> float`, nawet jeśli w runtime ktoś poda jej napis `"8000"` wczytany z niezweryfikowanego JSON-a z zewnętrznego API! `mypy` chroni **Twój własny kod przed błędami na styku własnych funkcji**, ale na granicy systemu (dane z HTTP, JSON od modelu LLM, zmienne środowiskowe) potrzebujesz walidacji w czasie wykonania — i właśnie do tego w kolejnych lekcjach użyjemy `Pydantic v2`.

Policzmy koszt i ograniczenia `mypy --strict`: na małym module z 2–5 plikami `mypy` kończy pracę w poniżej 1 sekundy (i utrzymuje lokalny cache `.mypy_cache/`, dzięki czemu kolejne uruchomienia trwają ułamek sekundy). Na dużym repozytorium (50 000 linii) bez cache pełna analiza potrafi zająć 10–25 sekund, a starsze biblioteki bez plików stubów (`.pyi`) mogą wymagać wpisów `ignore_missing_imports = true` wyłącznie dla konkretnego modułu zewnętrznego. Nigdy jednak nie wyłączaj `strict = true` globalnie w nowym projekcie AI — najdroższe błędy w pipeline'ach RAG i agentowych to właśnie pomylenie obiektu odpowiedzi z tekstem albo nieobsłużony przypadek `None` w zwróconych narzędziach.

## 4. Pierwszy projekt, celowe psucie i test mutacyjny

Zbudujmy konkretny, użyteczny przykład dla LLM Engineera: deterministyczny kalkulator kosztu pojedynczego wywołania API modelu uwzględniający **Prompt Caching** (buforowanie prefiksu promptu). Zauważ jedną ważną regułę domenową w kodzie: u dostawców takich jak OpenAI czy Anthropic `tokeny_z_cache` są **podzbiorem** `tokeny_wejsciowe` (a nie osobną dodatkową pulą). Jeśli zapomnisz odjąć `tokeny_z_cache` od `tokeny_wejsciowe`, policzysz za te same tokeny dwa razy — raz po pełnej stawce i drugi raz po stawce cache!

Najpierw spójrz na plik `kalkulator_kosztu.py`. Używamy tu `@dataclass(frozen=True, slots=True)` — niemutowalnego rekordu z kompaktowym układem pamięci (bez słownika `__dict__` na każdą instancję, co w dużych tablicach rekordów oszczędza pamięć podobnie jak `struct` w Go; szczegóły rozbierzemy w Module 1).

```python
# plik: 01-warsztat-jakosci/kalkulator_kosztu.py
"""Prosty kalkulator kosztu tokenów demonstrujący ścisłe typowanie w Pythonie."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class CennikModelu:
    """Stawki w dolarach amerykańskich za 1 milion tokenów."""

    nazwa: str
    wejscie_za_1m_usd: float
    wyjscie_za_1m_usd: float
    cache_wejscie_za_1m_usd: float


def policz_koszt_zapytania(
    cennik: CennikModelu,
    tokeny_wejsciowe: int,
    tokeny_wyjsciowe: int,
    tokeny_z_cache: int = 0,
) -> float:
    """Zwraca koszt pojedynczego wywołania LLM w USD.

    `tokeny_z_cache` stanowią podzbiór `tokeny_wejsciowe` obsłużony z Prompt Cache.
    """
    if tokeny_wejsciowe < 0 or tokeny_wyjsciowe < 0 or tokeny_z_cache < 0:
        raise ValueError("Liczba tokenów nie może być ujemna.")
    if tokeny_z_cache > tokeny_wejsciowe:
        raise ValueError(
            "Liczba tokenów z cache nie może przekraczać łącznej liczby tokenów wejściowych."
        )

    tokeny_pelne = tokeny_wejsciowe - tokeny_z_cache
    koszt_wejscia = (tokeny_pelne / 1_000_000) * cennik.wejscie_za_1m_usd
    koszt_cache = (tokeny_z_cache / 1_000_000) * cennik.cache_wejscie_za_1m_usd
    koszt_wyjscia = (tokeny_wyjsciowe / 1_000_000) * cennik.wyjscie_za_1m_usd
    return round(koszt_wejscia + koszt_cache + koszt_wyjscia, 8)


def main() -> None:
    przykladowy_cennik = CennikModelu(
        nazwa="frontier-standard",
        wejscie_za_1m_usd=3.00,
        wyjscie_za_1m_usd=15.00,
        cache_wejscie_za_1m_usd=0.30,
    )
    bez_cache = policz_koszt_zapytania(przykladowy_cennik, 8_000, 400, tokeny_z_cache=0)
    z_cache = policz_koszt_zapytania(przykladowy_cennik, 8_000, 400, tokeny_z_cache=7_200)
    oszczednosc_pct = ((bez_cache - z_cache) / bez_cache) * 100
    print(f"Model: {przykladowy_cennik.nazwa}")
    print(f"Koszt bez cache: ${bez_cache:.6f}")
    print(f"Koszt z cache:   ${z_cache:.6f}")
    print(f"Oszczędność:     {oszczednosc_pct:.1f}%")


if __name__ == "__main__":
    main()
```

Policzmy ręcznie wynik dla naszego przykładu, żeby sprawdzić intuicję przed odpaleniem testów. Mamy 8 000 tokenów wejściowych i 400 wyjściowych przy cenniku \$3,00 / 1M wejście, \$15,00 / 1M wyjście oraz \$0,30 / 1M wejście z cache:
- Bez cache: $\frac{8\thinspace 000}{10^6} \times 3 + \frac{400}{10^6} \times 15 = 0{,}024 + 0{,}006 = 0{,}030\text{ USD}$.
- Gdy 7 200 tokenów (90% wejścia — stały prompt systemowy + definicje narzędzi) trafia w cache, a tylko 800 tokenów jest świeże: $\frac{800}{10^6} \times 3 + \frac{7\thinspace 200}{10^6} \times 0{,}30 + \frac{400}{10^6} \times 15 = 0{,}0024 + 0{,}00216 + 0{,}006 = 0{,}01056\text{ USD}$.

Koszt pojedynczego zapytania spada z 3 centów do niewiele ponad 1 centa (oszczędność **64,8%** na całym wywołaniu, mimo że tokeny wyjściowe nie są buforowane). Zapisujemy te dokładne wartości w teście `test_kalkulator_kosztu.py`, używając `pytest.approx` ze względu na arytmetykę zmiennoprzecinkową IEEE 754.

```python
# plik: 01-warsztat-jakosci/test_kalkulator_kosztu.py
"""Testy jednostkowe kalkulatora kosztu tokenów."""

from __future__ import annotations

import pytest

from kalkulator_kosztu import CennikModelu, policz_koszt_zapytania

CENNIK = CennikModelu(
    nazwa="frontier-standard",
    wejscie_za_1m_usd=3.00,
    wyjscie_za_1m_usd=15.00,
    cache_wejscie_za_1m_usd=0.30,
)


def test_koszt_bez_cache() -> None:
    # 8000 * 3 / 1e6 = 0.024; 400 * 15 / 1e6 = 0.006 -> razem 0.030 USD
    assert policz_koszt_zapytania(CENNIK, 8_000, 400) == pytest.approx(0.03)


def test_koszt_z_prompt_cache() -> None:
    # 800 * 3 / 1e6 = 0.0024; 7200 * 0.30 / 1e6 = 0.00216; 400 * 15 / 1e6 = 0.006 -> 0.01056
    assert policz_koszt_zapytania(CENNIK, 8_000, 400, tokeny_z_cache=7_200) == pytest.approx(
        0.01056
    )


def test_odrzuca_ujemne_tokeny() -> None:
    with pytest.raises(ValueError, match="nie może być ujemna"):
        policz_koszt_zapytania(CENNIK, -1, 100)


def test_odrzuca_cache_wiekszy_niz_wejscie() -> None:
    with pytest.raises(ValueError, match="nie może przekraczać"):
        policz_koszt_zapytania(CENNIK, 1_000, 100, tokeny_z_cache=1_500)
```

Uruchomienie pełnego łańcucha jakości w katalogu `00-srodowisko-i-narzedzia/code/01-warsztat-jakosci` (w środowisku `nix-shell ../../../shell.nix`):

```bash
cd 00-srodowisko-i-narzedzia/code/01-warsztat-jakosci
uv sync
uv run ruff check .
uv run mypy .
uv run pytest -v
uv run python kalkulator_kosztu.py
```

Prawdziwe wyjście z weryfikacji na maszynie (szczegóły w [dzienniku weryfikacji](weryfikacja/01-nowoczesny-python-uv-ruff-mypy.md)):

```text
Resolved 14 packages in 3ms
Checked 12 packages in 0.27ms
All checks passed!
Success: no issues found in 2 source files
...
test_kalkulator_kosztu.py::test_koszt_bez_cache PASSED                   [ 25%]
test_kalkulator_kosztu.py::test_koszt_z_prompt_cache PASSED              [ 50%]
test_kalkulator_kosztu.py::test_odrzuca_ujemne_tokeny PASSED             [ 75%]
test_kalkulator_kosztu.py::test_odrzuca_cache_wiekszy_niz_wejscie PASSED [100%]
============================== 4 passed in 0.01s ===============================
Model: frontier-standard
Koszt bez cache: $0.030000
Koszt z cache:   $0.010560
Oszczędność:     64.8%
```

Skąd jednak masz pewność, że testy nie przechodzą przypadkiem i naprawdę chronią logikę biznesową? Stosujemy **test mutacyjny** (*mutation testing*): celowo wprowadzamy subtelny błąd w kodzie produkcyjnym i sprawdzamy, czy przynajmniej jeden test natychmiast pada („zabija mutanta”). Podczas tworzenia tego modułu już sam `ruff` złapał realny błąd formatowania importów (`I001 [*] Import block is un-sorted or un-formatted`), gdy między `import pytest` a `from kalkulator_kosztu ...` zabrakło pustej linii rozdzielającej paczki zewnętrzne od lokalnych.

Następnie w `kalkulator_kosztu.py` celowo popsuliśmy linię `tokeny_pelne = tokeny_wejsciowe - tokeny_z_cache` na `tokeny_pelne = tokeny_wejsciowe` (klasyczny błąd podwójnego naliczania tokenów z cache). Oto rzeczywisty wynik uruchomienia `uv run pytest -q` na zmutowanym kodzie:

```text
FAILED test_kalkulator_kosztu.py::test_koszt_z_prompt_cache
E       assert 0.03216 == 0.01056 ± 1.1e-08
E         Obtained: 0.03216
E         Expected: 0.01056 ± 1.1e-08
```

Mutacja została natychmiast zabita (`MUTATION KILLED OK`), po czym cofnęliśmy zmianę i potwierdziliśmy ponownie 4/4 zielonych testów. Tę samą dyscyplinę — `ruff`, `mypy --strict`, `pytest` oraz test mutacyjny — będziemy powtarzać w każdym kolejnym module kursu.

## Ćwiczenia

1. **Diagnoza błędu typów (statyczna vs runtime):** W kopii pliku `kalkulator_kosztu.py` zmień na chwilę wywołanie w `main()` na `policz_koszt_zapytania(przykladowy_cennik, "8000", 400)`. Uruchom kolejno `uv run mypy .` oraz `uv run python kalkulator_kosztu.py`. Porównaj komunikaty obu narzędzi i wyjaśnij, na którym etapie nastąpiła awaria w każdym z nich. Następnie cofnij zmianę.
2. **Rozszerzenie kalkulatora o rabat Batch API:** Dostawcy tacy jak OpenAI i Anthropic oferują tryb asynchroniczny *Batch API* z rabatem 50% na tokeny. Dodaj opcjonalny parametr `tryb_batch: bool = False` do funkcji `policz_koszt_zapytania` (tak, aby w trybie batch końcowy koszt był dzielony przez 2) oraz dopisz test w `test_kalkulator_kosztu.py`. Zrób własny test mutacyjny (np. usuń dzielenie przez 2) i sprawdź, czy Twój nowy test zabija mutację.
3. **Decyzja projektowa (CI):** Twój kolega z zespołu proponuje, żeby nie commitować `uv.lock` do repozytorium aplikacji webowej, bo „`uv` i tak zawsze zainstaluje najnowsze poprawki bezpieczeństwa”. Podaj dwa konkretne argumenty inżynierskie przeciwko tej propozycji i napisz komendę `uv`, która wymusza zgodność z plikiem blokady w CI.

<details>
<summary>Rozwiązania referencyjne</summary>

1. **Diagnoza błędu typów:**
   - `uv run mypy .` natychmiast odrzuca kod przed jego uruchomieniem z komunikatem `Argument 2 to "policz_koszt_zapytania" has incompatible type "str"; expected "int"`.
   - Z kolei `uv run python kalkulator_kosztu.py` uruchamia program bez sprawdzenia sygnatury funkcji i wywala się dopiero w głębi funkcji przy porównaniu `tokeny_wejsciowe < 0` z błędem `TypeError: '<' not supported between instances of 'str' and 'int'`. To dowodzi w praktyce, że adnotacje typów Pythona nie są weryfikowane przez interpreter w czasie wykonania.

2. **Rozszerzenie o `tryb_batch`:**
   - Dodaj parametr `tryb_batch: bool = False` w sygnaturze `policz_koszt_zapytania`. Przed `return` policz `suma = koszt_wejscia + koszt_cache + koszt_wyjscia`, następnie `if tryb_batch: suma *= 0.5` i zwróć `round(suma, 8)`.
   - Test dla 8 000 wejścia / 400 wyjścia bez cache w trybie batch musi dać dokładnie `pytest.approx(0.015)` (połowa z `0.030`). Usunięcie linii `suma *= 0.5` powoduje `assert 0.03 == 0.015`, co potwierdza zabicie mutacji.

3. **Dlaczego zawsze commitujemy `uv.lock` w aplikacjach:**
   - Po pierwsze, brak `uv.lock` łamie powtarzalność buildów: drobna zmiana w paczce przechodniej (np. zmiana domyślnego timeoutu w `httpx` lub schematu serializacji w `pydantic`) może zepsuć produkcyjny deployment mimo zerowych zmian w Twoim kodzie i uniemożliwić odtworzenie błędu lokalnie.
   - Po drugie, aktualizacje bezpieczeństwa powinny trafiać do repozytorium świadomie (np. przez cotygodniowy PR `uv lock --upgrade` przechodzący pełne testy i Eval Gate), a nie losowo podczas wdrożenia hotfixa.
   - Komenda CI wymuszająca ścisłą zgodność z plikiem blokady to `uv sync --frozen` (lub `uv sync --frozen --no-dev` w obrazie produkcyjnym Docker).

</details>

## Ściągawka

| Narzędzie / plik | Odpowiednik w Go / Dart | Co dokładnie robi | Komenda w projekcie |
| :--- | :--- | :--- | :--- |
| `pyproject.toml` | `go.mod` / `pubspec.yaml` | Deklaracja zależności i konfiguracja narzędzi | Edytowany ręcznie lub przez `uv add` |
| `uv.lock` | `go.sum` / `pubspec.lock` | Deterministyczne przypięcie wersji i haszy dla wszystkich platform | `uv sync` / `uv sync --frozen` |
| `.venv/` | Lokalna izolacja zależności | Symlink do Pythona + prywatne `site-packages` (ignorowane w Git) | Zarządzane automatycznie przez `uv` |
| `ruff` | `gofmt` + `go vet` / `dart format` | Błyskawiczny linter AST i formater w Rust | `uv run ruff check .` i `uv run ruff format .` |
| `mypy --strict` | Type-checker kompilatora / `dart analyze` | Statyczna analiza typów przed uruchomieniem (nie działa w runtime!) | `uv run mypy .` |
| `pytest` | `go test` / `dart test` | Uruchamianie testów jednostkowych i integracyjnych | `uv run pytest -v` |

## Podsumowanie

1. Wirtualne środowisko `.venv` nie jest kontenerem, lecz prostym mechanizmem przekierowania `sys.path` interpretera na prywatny katalog `site-packages` projektu, co całkowicie izoluje jego zależności od reszty systemu.
2. `uv` zastępuje stary łańcuch `pip` + `venv` + `poetry`: rozwiązuje zależności w milisekundach algorytmem PubGrub, zapisuje deterministyczny `uv.lock` i współdzieli rozpakowane pakiety między projektami przez globalny cache bez kopiowania bajtów na dysk.
3. `ruff` i `mypy --strict` dają w Pythonie dyscyplinę znaną z Go i Darta, ale pamiętaj o kluczowej różnicy: adnotacje typów nie działają w runtime, więc dane z zewnątrz nadal wymagają walidacji (`Pydantic v2`).
4. Zielone testy bez testu mutacyjnego dają złudne poczucie bezpieczeństwa — celowe zepsucie kluczowej linii logiki potwierdza, że test rzeczywiście broni kontraktu.

---

**Następna lekcja:** [2. Konfiguracja, sekrety (`pydantic-settings`) i infrastruktura lokalna (`docker-compose`)](02-konfiguracja-sekrety-i-docker.md) · [Spis treści modułu](README.md) · [Spis treści serii](../README.md)
