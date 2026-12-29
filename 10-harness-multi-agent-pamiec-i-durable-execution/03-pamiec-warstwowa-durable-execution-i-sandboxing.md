---
id: llm-eng-10-03
title: Pamięć warstwowa, Durable Execution i realny Sandboxing kontenerowy
difficulty: Zaawansowany
section: Część IV — Agenci, Tool Use, MCP i Harness Engineering
prerequisites:
  - 02-multi-agent-subagenci-i-protokol-a2a.md
---

# 3. Pamięć warstwowa, Durable Execution i realny Sandboxing kontenerowy

## Informacje o module

- **Poziom trudności:** Zaawansowany.
- **Wymagania wstępne:** [Lekcja 2: Multi-Agent i A2A](02-multi-agent-subagenci-i-protokol-a2a.md) oraz [Moduł 9: LangGraph Checkpointing](../09-mcp-pydanticai-langgraph/03-langgraph-pamiec-i-sandboxing.md).
- **Cele nauki:** Po tej lekcji potrafisz:
  1. Zaprojektować **pamięć warstwową agenta** (*working* → *episodic* → *semantic*) z wersjonowaniem faktów, rozwiązywaniem sprzeczności, TTL i twardą izolacją `user_id`.
  2. Zastosować wzorzec **Durable Execution** (dziennik ukończonych aktywności znany z **Temporal**), dzięki któremu wielokrokowy agent po awarii podu wznawia pracę bez powtarzania drogich wywołań LLM ani efektów ubocznych.
  3. Udowodnić testem red-teamingowym, dlaczego blacklista napisów w Pythonie nie jest sandboxem, i zbudować bezpieczną izolację kontenerową (**Docker `--network=none --read-only --cap-drop=ALL`**) oraz wskazać kiedy sięgnąć po mikro-VM (**Firecracker / E2B / Modal Sandbox**).

---

Większość poradników o agentach AI kończy się na 5-sekundowym demie w terminalu. Kiedy jednak wdrażasz agenta, który ma działać w firmie tygodniami, obsługiwać setki użytkowników i generować lub uruchamiać kod, zderzasz się natychmiast z trzema trudnymi problemami inżynierskimi:
1. **Amnezja i sprzeczne fakty między sesjami:** jeśli wrzucasz całą historię wszystkich rozmów do jednej bazy wektorowej RAG, po miesiącu model znajduje jednocześnie stary fakt „waluta = PLN” i nowy fakt „waluta = EUR”, nie wiedząc, który jest aktualny — a w najgorszym razie myli preferencje dwóch różnych użytkowników.
2. **Kruchość wielokrokowych procesów przy awariach infrastruktury:** w Kubernetesie pod może zostać zrestartowany w dowolnej sekundzie (deployment, OOMKill, aktualizacja węzła). Jeśli agent padnie w kroku 2 po drogim kroku 1, tracisz postęp albo płacisz podwójnie i duplikujesz efekty uboczne w systemach zewnętrznych.
3. **Zagrożenie wykonania złośliwego kodu wygenerowanego przez LLM:** gdy agent ma narzędzie `uruchom_pythona` (np. do analizy danych CSV lub weryfikacji obliczeń), *Indirect Prompt Injection* w analizowanym pliku potrafi nakłonić model do wygenerowania kodu wykradającego zmienne środowiskowe (`OPENAI_API_KEY`, hasło do Postgresa) z kontenera aplikacji!

W tej lekcji rozkładamy na czynniki pierwsze wszystkie trzy mechanizmy i budujemy dla nich solidne, zweryfikowane rozwiązania w Pythonie.

## 1. Pamięć warstwowa: Working, Episodic, Semantic

Zamiast mieszać wszystko w jednej bezkształtnej tabeli embeddingów, dojrzałe systemy agentowe (zgodnie z taksonomią kognitywną przyjętą w inżynierii AI) dzielą pamięć na **trzy osobne warstwy o różnych cyklach życia**:

| Warstwa pamięci | Co przechowuje | Cykl życia | Typowy magazyn |
| :--- | :--- | :--- | :--- |
| **Working Memory** *(robocza)* | Bieżące okno rozmowy i wyniki bieżącej pętli narzędziowej | Jedna sesja (minuty) | Okno kontekstowe + offloading / kompakcja (Lekcja 1) |
| **Episodic Memory** *(epizodyczna)* | Konkretne wnioski z przeszłych zadań (*„przy migracji tabeli SQL zawsze dodawaj `LIMIT`”*, sukces/porażka) | Dni – miesiące (rosnący dziennik doświadczeń) | SQLite / Postgres + opcjonalny indeks semantyczny po opisie zadania |
| **Semantic Memory** *(semantyczna)* | Trwałe, ustrukturyzowane fakty i preferencje użytkownika (`klucz → wartość`, np. `waluta = EUR`, `strefa_czasowa = Europe/Warsaw`) | Do nadpisania lub wygaśnięcia (**TTL**) | Relacyjna tabela z kluczem głównym `(user_id, klucz)` i numerem wersji |

Zwróć uwagę na trzy mechanizmy ochronne, bez których pamięć semantyczna szybko zamienia się w źródło halucynacji i wycieków:
- **Konsolidacja i wersjonowanie (`ON CONFLICT DO UPDATE`):** kiedy użytkownik zmienia preferencję z `PLN` na `EUR`, **nie dopisujemy drugiego rekordu**, lecz nadpisujemy wartość i inkrementujemy `wersja` (`1 → 2`). Dzięki temu w kontekście agenta nigdy nie krążą jednocześnie dwa sprzeczne fakty.
- **TTL (*Time-To-Live*):** wiele faktów ma naturalną datę ważności (np. „pracuję nad raportem Q3”, „obecny sprint to S42”). Filtr `WHERE wygasa_ts > ?` automatycznie usuwa przestarzały kontekst bez ręcznego czyszczenia.
- **Twarda izolacja po `user_id`:** każde zapytanie `SELECT` i `INSERT` jest sparametryzowane identyfikatorem uwierzytelnionego użytkownika (nigdy pochodzącym z tekstu promptu!), co całkowicie wyklucza wyciek pamięci między najemcami.

## 2. Durable Execution (wzorzec Temporal) — jak przeżyć restart w połowie workflow

Wyobraź sobie 4-etapowy proces finansowy realizowany przez agenta:
1. Krok 1: analiza 40-stronicowej umowy przez drogi model Frontier (koszt \$0,35, czas 18 s).
2. Krok 2: wywołanie API zewnętrznego systemu ERP w celu weryfikacji limitu kredytowego.
3. Krok 3: wygenerowanie rekomendacji i zapis do bazy.
4. Krok 4: wysłanie e-maila do klienta.

Co się dzieje, jeśli dokładnie w kroku 2 serwer ERP zwróci błąd sieciowy albo Kubernetes zrestartuje kontener? W zwykłym skrypcie `asyncio` masz tylko dwa złe wyjścia: albo proces przepada, albo uruchamiasz cały workflow od zera — **płacąc ponownie \$0,35 za krok 1** (i ryzykując, że niedeterministyczny LLM tym razem wygeneruje inny plan!).

Właśnie ten problem rozwiązuje **Durable Execution** (w skali enterprise realizowany przez platformę **Temporal**, a w naszym kodzie zobrazowany w 30 liniach w `DziennikDurableExecution`):
- **Deterministyczny dziennik aktywności (*Event History / Journal*):** każda niedeterministyczna operacja lub kosztowne wywołanie (LLM, zewnętrzne API, zapis do bazy) jest opakowana jako **aktywność** z unikalnym kluczem `(workflow_id, krok_id)`.
- **Mechanizm *Replay* po awarii:** gdy proces wstaje po restarcie i wywołuje ten sam kod workflow z tym samym `workflow_id`, silnik sprawdza najpierw dziennik. Jeśli `(wf-900, krok_1)` ma już zapisany wynik JSON w bazie, **nie uruchamia funkcji `krok_1_drogi_llm()` drugi raz** — natychmiast zwraca zapamiętany wynik za \$0 i w 0 ms, po czym przechodzi prosto do ponowienia `krok_2`!

> **Złota zasada Durable Execution:** kod orkiestrujący (*workflow*) między aktywnościami musi być **deterministyczny** (np. nie używaj w nim gołego `random.random()` ani `datetime.now()` poza aktywnością), natomiast wszystkie wywołania sieciowe, LLM i efekty uboczne zamykasz w osobnych, idempotentnych aktywnościach.

```mermaid
flowchart LR
    K1["Krok 1: drogi LLM (wf-900, krok_1)"] --> DB["Dziennik aktywności (SQLite/Postgres/Temporal)"]
    DB --> K2["Krok 2: API ERP -> CRASH!"]
    K2 -.->|"restart procesu"| R1["Krok 1: REPLAY z dziennika ($0, 0 wywołań)"]
    R1 --> R2["Krok 2: ponowna próba -> SUKCES"]
```

## 3. Dlaczego blacklista w Pythonie NIE jest sandboxem (i jak izolować kod naprawdę)

Gdy zespoły po raz pierwszy dają agentowi narzędzie uruchamiające kod Pythona (`exec()`), niemal zawsze wpadają na ten sam, pozornie sprytny pomysł: *„Zablokuję `import os`, `import subprocess` i `import socket` sprawdzając napis w stringu albo w AST, i będzie bezpiecznie!”*.

To klasyczny błąd bezpieczeństwa, którego upadek dowodzimy w naszym teście red-teamingowym:
- Dynamiczny import przez sklejenie napisów: `__import__("soc" + "ket")` albo `getattr(__builtins__, "__imp" + "ort__")("os")` bez problemu omija każdą czarną listę napisów.
- Nawet zaawansowane filtry AST w CPythonie da się obejść przez introspekcję obiektów (`().__class__.__base__.__subclasses__()`), która pozwala dotrzeć do klas wykonujących polecenia systemowe bez użycia słowa `import`!

Dlatego w produkcji obowiązuje twarda zasada: **interpreter Pythona NIE jest granicą bezpieczeństwa**. Kod generowany przez LLM zawsze uruchamiamy poza głównym procesem aplikacji, w jednej z dwóch prawdziwych warstw izolacji:

1. **Efemeryczny, utwardzony kontener Docker (minimum dla systemów wewnętrznych B2B):** każde uruchomienie startuje czysty kontener z zestawem flag w `zbuduj_polecenie_docker_sandbox`:
   - `--rm` — natychmiastowe usunięcie kontenera po zakończeniu,
   - `--network=none` — fizyczny brak interfejsów sieciowych (zero szans na eksfiltrację danych ani skanowanie sieci wewnętrznej / AWS IMDS `169.254.169.254`),
   - `--read-only` + `--tmpfs=/tmp:rw,noexec,nosuid,size=16m` — główny system plików tylko do odczytu, a katalog `/tmp` w RAM z limitem 16 MB i zakazem uruchamiania binarek (`noexec`),
   - `--cap-drop=ALL --security-opt=no-new-privileges --user=65534:65534` — usunięcie wszystkich uprawnień jądra Linux (*capabilities*) i praca jako nieuprzywilejowany użytkownik `nobody`,
   - `--memory=128m --cpus=0.5 --pids-limit=32` — twarda ochrona przed atakami DoS (*fork bomb* i alokacja pamięci w pętli),
   - `python -I` — tryb izolowany Pythona (ignoruje zmienne `PYTHONPATH` i katalog bieżący).
2. **Mikro-VM (Firecracker / E2B / Modal Sandbox / gVisor — standard dla multi-tenant SaaS):** zwykłe kontenery Docker nadal współdzielą **jedno jądro Linuxa** z hostem. Gdy uruchamiasz niezaufany kod wielu zewnętrznych klientów w SaaS, standardem jest wirtualizacja sprzętowa (mikro-VM **Firecracker** uruchamiana w ~125 ms przez **E2B** lub **Modal Sandbox**) albo wirtualizacja wywołań systemowych (**gVisor**), które zamykają klasę ataków *kernel exploit / container escape*.

## 4. Kompletny kod — omówienie i weryfikacja

Poniższy pakiet `03-pamiec-durable-sandbox` implementuje wszystkie trzy opisane filary w czystym, ściśle typowanym Pythonie (`mypy --strict`, zero zewnętrznych bibliotek uruchomieniowych):
- **`PamiecWarstwowaSQLite`** — tabele `fakty_semantyczne` (wersjonowanie `ON CONFLICT`, wygasanie `TTL`, klucz `(user_id, klucz)`) oraz `epizody` (pamięć doświadczeń z oznaczeniem sukcesu).
- **`DziennikDurableExecution`** — trwały dziennik aktywności SQLite demonstrujący dokładny mechanizm *replay* z platformy Temporal.
- **`naiwny_filtr_stringow_przepuszcza`** oraz **`zbuduj_polecenie_docker_sandbox`** — zestawienie dowodu red-teamingowego (dlaczego blacklista zawodzi) z produkcyjnym generatorem flag utwardzonego kontenera.

```toml
# plik: 03-pamiec-durable-sandbox/pyproject.toml
[project]
name = "m10-pamiec-durable-sandbox"
version = "0.1.0"
description = "Moduł 10, Lekcja 3: Pamięć warstwowa (SQLite), Durable Execution i realny Sandboxing kontenerowy."
requires-python = ">=3.12"
dependencies = [
    "pydantic>=2.10.0",
]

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

```python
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
```

```python
# plik: 03-pamiec-durable-sandbox/test_pamiec_durable_sandbox.py
"""Testy pamięci warstwowej (wersjonowanie + TTL), Durable Execution i realnego sandboxa."""

from __future__ import annotations

from pathlib import Path

import pytest

from pamiec_durable_sandbox import (
    DziennikDurableExecution,
    PamiecWarstwowaSQLite,
    naiwny_filtr_stringow_przepuszcza,
    zbuduj_polecenie_docker_sandbox,
)


def test_pamiec_warstwowa_wersjonuje_fakty_respektuje_ttl_i_izoluje_uzytkownikow(
    tmp_path: Path,
) -> None:
    pamiec = PamiecWarstwowaSQLite(tmp_path / "memory.db")
    v1 = pamiec.zapisz_fakt("u1", "waluta", "PLN", ttl_s=60.0, teraz_ts=1000.0)
    v2 = pamiec.zapisz_fakt("u1", "waluta", "EUR", ttl_s=60.0, teraz_ts=1010.0)
    pamiec.zapisz_fakt("u2", "waluta", "USD", ttl_s=60.0, teraz_ts=1010.0)

    assert (v1, v2) == (1, 2)
    assert pamiec.pobierz_aktywne_fakty("u1", teraz_ts=1020.0) == {"waluta": "EUR"}
    assert pamiec.pobierz_aktywne_fakty("u2", teraz_ts=1020.0) == {"waluta": "USD"}
    # Po upływie TTL wygasły fakt nie wraca do kontekstu
    assert pamiec.pobierz_aktywne_fakty("u1", teraz_ts=1200.0) == {}

    pamiec.zapisz_epizod("u1", "migracja_sql", "Zawsze sprawdzaj LIMIT przed SELECT", sukces=True)
    epizody = pamiec.pobierz_epizody("u1")
    assert epizody == [("migracja_sql", "Zawsze sprawdzaj LIMIT przed SELECT", True)]


def test_durable_execution_nie_powtarza_ukonczonego_kroku_po_awarii(tmp_path: Path) -> None:
    dziennik = DziennikDurableExecution(tmp_path / "durable.db")
    licznik_kroku_1 = 0
    licznik_kroku_2 = 0

    def krok_1_drogi_llm() -> dict[str, object]:
        nonlocal licznik_kroku_1
        licznik_kroku_1 += 1
        return {"plan": "wygeneruj_raport_q3"}

    def krok_2_niestabilne_api(ma_pasc: bool) -> dict[str, object]:
        nonlocal licznik_kroku_2
        licznik_kroku_2 += 1
        if ma_pasc:
            raise ConnectionError("Symulowany restart podu w kroku 2!")
        return {"status": "wyslano"}

    # Przebieg 1: krok 1 udany, krok 2 pada (crash serwera)
    w1 = dziennik.wykonaj_aktywnosc("wf-900", "krok_1", krok_1_drogi_llm)
    assert w1 == {"plan": "wygeneruj_raport_q3"}
    with pytest.raises(ConnectionError):
        dziennik.wykonaj_aktywnosc("wf-900", "krok_2", lambda: krok_2_niestabilne_api(True))

    # Przebieg 2 po restarcie: krok 1 odtwarzany z dziennika (licznik nadal == 1!), krok 2 kończy
    dziennik_po_restarcie = DziennikDurableExecution(tmp_path / "durable.db")
    w1_replay = dziennik_po_restarcie.wykonaj_aktywnosc("wf-900", "krok_1", krok_1_drogi_llm)
    w2_ok = dziennik_po_restarcie.wykonaj_aktywnosc(
        "wf-900", "krok_2", lambda: krok_2_niestabilne_api(False)
    )
    assert w1_replay == w1
    assert w2_ok == {"status": "wyslano"}
    assert licznik_kroku_1 == 1
    assert licznik_kroku_2 == 2


def test_red_team_obejscie_blacklisty_vs_flaga_izolacji_docker() -> None:
    obejscie = 's = __import__("soc" + "ket"); print(s.__name__)'
    # Dowód red-teamingowy: naiwny filtr napisów przepuszcza dynamiczny import!
    assert naiwny_filtr_stringow_przepuszcza(obejscie) is True

    cmd = zbuduj_polecenie_docker_sandbox("print(2 + 2)")
    assert "--network=none" in cmd
    assert "--read-only" in cmd
    assert "--cap-drop=ALL" in cmd
    assert "--user=65534:65534" in cmd
    assert "--pids-limit=32" in cmd
```

### Analiza testów jednostkowych

- `test_pamiec_warstwowa_wersjonuje_fakty_respektuje_ttl_i_izoluje_uzytkownikow` dowodzi konsolidacji (`PLN` → `EUR`, wersja `2`), braku przecieku między `u1` i `u2` oraz automatycznego wygasania faktów po upływie `TTL` (`teraz_ts=1200.0`).
- `test_durable_execution_nie_powtarza_ukonczonego_kroku_po_awarii` symuluje fizyczny restart procesu (nowa instancja `DziennikDurableExecution` na tej samej bazie SQLite) i udowadnia asercją `assert licznik_kroku_1 == 1`, że drogi krok 1 nie wykonał się drugi raz, podczas gdy krok 2 został bezpiecznie ponowiony.
- `test_red_team_obejscie_blacklisty_vs_flaga_izolacji_docker` w jednym teście pokazuje słabość filtrów napisów (`__import__("soc" + "ket")`) oraz kompletność flag twardego sandboxa kontenerowego.

> [!NOTE] [TODO: DOCKER]
> Rzeczywiste wykonanie wygenerowanego polecenia `zbuduj_polecenie_docker_sandbox("print(2 + 2)")` na demonie Dockera (wraz z weryfikacją błędu sieci dla `urllib`) realizujesz w Fazie 2 po uruchomieniu lokalnego silnika Docker/OrbStack/Colima.

Szczegóły weryfikacji w [dzienniku weryfikacji](weryfikacja/03-pamiec-warstwowa-durable-execution-i-sandboxing.md).

## Ćwiczenia

1. **Pamięć semantyczna i RODO (*Right to be Forgotten*):** Dodaj do `PamiecWarstwowaSQLite` metodę `usun_wszystkie_dane_uzytkownika(user_id: str) -> int`, która usuwa wszystkie fakty i epizody użytkownika w jednej transakcji SQLite.
2. **Temporal vs LangGraph Checkpointer:** Kiedy w projekcie wystarczy `LangGraph` + `AsyncPostgresSaver`, a kiedy warto sięgnąć po pełny silnik **Temporal**?
3. **Timeout wykonania w sandboxie Docker:** Komenda `zbuduj_polecenie_docker_sandbox` limituje pamięć (`128m`), CPU (`0.5`) i procesy (`32`), ale nie przerywa nieskończonej pętli `while True: pass`. Jak bezpiecznie wymusić maksymalny czas życia kontenera (np. 10 s) z poziomu Pythona?

<details>
<summary>Rozwiązania referencyjne</summary>

1. **Transakcyjne kasowanie RODO:**
   - W jednym bloku `with sqlite3.connect(self._sciezka) as conn:` wykonujesz `cur1 = conn.execute("DELETE FROM fakty_semantyczne WHERE user_id = ?", (user_id,))` oraz `cur2 = conn.execute("DELETE FROM epizody WHERE user_id = ?", (user_id,))` i zwracasz `cur1.rowcount + cur2.rowcount`. Dzięki pojedynczej transakcji nie powstaje stan częściowego usunięcia.
2. **LangGraph vs Temporal:**
   - `LangGraph` + `AsyncPostgresSaver` świetnie wystarcza dla grafów konwersacyjnych, pętli agentowych i HITL żyjących w obrębie jednej aplikacji Pythona.
   - **Temporal** wygrywa w systemach wieloserwisowych (Python + Go + TypeScript), przy wielotygodniowych procesach biznesowych z timerami (`sleep(days=7)`), złożonymi politykami retry/backoff, sygnałami zewnętrznymi i rygorystycznym audycie historii wykonań.
3. **Twardy timeout wykonania kontenera:**
   - Nadajesz kontenerowi unikalną nazwę (`--name sandbox-<uuid>`), uruchamiasz go przez `asyncio.wait_for(proc.communicate(), timeout=10.0)` (lub `subprocess.run(..., timeout=10)`), a w bloku `except TimeoutError:` wywołujesz `docker rm -f sandbox-<uuid>`. Samo zabicie klienta `docker run` po stronie Pythona bez `docker rm -f` mogłoby zostawić osierocony kontener działający w tle na demonie Dockera!

</details>

## Ściągawka

| Warstwa | Narzędzie / wzorzec | Kluczowa gwarancja |
| :--- | :--- | :--- |
| Pamięć semantyczna | SQLite / Postgres + `wersja` + `TTL` + `user_id` | Konsolidacja bez sprzecznych faktów i zero wycieków między użytkownikami |
| Pamięć epizodyczna | Dziennik wniosków (`zadanie`, `wniosek`, `sukces`) | Agent nie powtarza błędów z poprzednich sesji |
| Durable Execution | Dziennik aktywności / **Temporal** | Brak podwójnych kosztów LLM i efektów ubocznych po crashu |
| Sandboxing kodu | Docker (`--network=none --read-only --cap-drop=ALL`) lub mikro-VM (**E2B / Firecracker**) | Realna izolacja jądra/hiperwizora zamiast kruchych blacklist w Pythonie |

## Podsumowanie

1. Pamięć produkcyjnego agenta rozdzielamy świadomie na **working** (kompakcja), **episodic** (wnioski z przeszłych zadań) i **semantic** (wersjonowane fakty z TTL i ścisłą izolacją `user_id`).
2. **Durable Execution** (dziennik aktywności / Temporal) chroni wielokrokowe przepływy przed awariami infrastruktury poprzez bezkosztowe odtwarzanie (*replay*) ukończonych kroków.
3. Nigdy nie buduj „sandboxa” na filtrach stringów ani AST w CPythonie — uruchamiaj wygenerowany kod wyłącznie w odciętym od sieci, nieuprzywilejowanym kontenerze z twardym timeoutem albo w mikro-VM (*Firecracker / E2B*).

---

**Poprzednia lekcja:** [2. Orkiestracja wieloagentowa (subagenci, izolacja kontekstu, budżet) i protokół A2A](02-multi-agent-subagenci-i-protokol-a2a.md) · **Następny moduł:** [Moduł 11: Obserwowalność (`Langfuse` + OpenTelemetry) i Systematyczne Evals w CI/CD](../11-evals-i-obserwowalnosc/README.md) · [Spis treści modułu](README.md) · [Spis treści serii](../README.md)
