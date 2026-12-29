---
id: llm-eng-10-01
title: Harness Engineering i Context Engineering dla pętli agentowych
difficulty: Zaawansowany
section: Część IV — Agenci, Tool Use, MCP i Harness Engineering
prerequisites:
  - ../09-mcp-pydanticai-langgraph/03-langgraph-pamiec-i-sandboxing.md
---

# 1. Harness Engineering i Context Engineering dla pętli agentowych

## Informacje o module

- **Poziom trudności:** Zaawansowany.
- **Wymagania wstępne:** [Moduł 5: Context Engineering](../05-context-engineering-i-structured-outputs/01-context-engineering-i-wersjonowanie-promptow.md) oraz [Moduł 9: MCP, PydanticAI i LangGraph](../09-mcp-pydanticai-langgraph/README.md).
- **Cele nauki:** Po tej lekcji potrafisz:
  1. Wyjaśnić paradygmat **Harness Engineering** (*Agent = Model + Harness*) i rolę deterministycznych sensorów (`ruff`, `mypy`, `pytest`, `AGENTS.md`) w budowaniu niezawodnych agentów długodziałających i kodujących.
  2. Zaimplementować trzy filary Context Engineeringu dla pętli narzędziowych: **Tool Output Offloading**, **Context Compaction** oraz **Progressive Disclosure** definicji narzędzi.

---

W 2026 roku w praktyce inżynierii oprogramowania (agenci kodujący, migracyjni, diagnostyczni i SRE) zaszła fundamentalna zmiana perspektywy. Przez pierwsze dwa lata ery LLM zespoły traktowały jakość agenta jak funkcję samego modelu: „jeśli agent się myli, czekamy na nowszą wersję GPT/Claude/Gemini”. Tymczasem na benchmarkach inżynierskich i w systemach produkcyjnych wielokrotnie wykazano, że **ten sam model Frontier** uruchomiony w lepiej zaprojektowanym otoczeniu inżynierskim (*harness*) potrafi zwiększyć skuteczność o 15–30 punktów procentowych przy równoczesnym obniżeniu kosztu tokenów o połowę.

Stąd narodziła się dyscyplina **Harness Engineering**, którą najlepiej zapamiętać za pomocą prostej analogii systemowej:
- **Model LLM = procesor (CPU):** potrafi świetnie rozumować nad tym, co ma w danym momencie w rejestrach, ale sam z siebie nie pamięta dysku, nie kompiluje kodu i nie pilnuje własnego budżetu.
- **Okno kontekstowe = pamięć RAM (i pamięć podręczna L1/L2):** mimo że nominalnie mieści 128k–1M tokenów, im więcej w nim szumu (surowych logów, powtarzających się tracebacków, nieużywanych definicji narzędzi), tym bardziej spada celność uwagi (*Context Rot*) i rośnie kwadratowy koszt sesji.
- **Harness = system operacyjny (OS):** deterministyczny kod w Pythonie/Go wokół modelu, który zarządza „pamięcią RAM” (offloading, kompakcja, progressive disclosure), dostarcza twarde sensory zwrotne (`ruff`, `mypy`, `pytest`), pilnuje budżetu i izoluje środowisko wykonania.

## 1. Agent = Model + Harness: dlaczego otoczenie wygrywa z promptem

Produkcyjny harness dla długodziałającego agenta (np. agenta wykonującego 15–40 kroków narzędziowych) opiera się na czterech warstwach:

1. **Deklaratywny kontekst projektu (`AGENTS.md` / reguły repozytorium):** zamiast wklejać ręcznie instrukcje architektury w każdym prompcie użytkownika, utrzymujesz w repozytorium zwięzły, wersjonowany plik zasad (`AGENTS.md`): jakie są komendy testów (`uv run pytest`), jakie konwencje typowania obowiązują (`mypy --strict`), jakich plików nie wolno dotykać (`.env`, migracje produkcyjne) oraz jakie są kryteria „gotowe”. Harness ładuje te reguły deterministycznie w stabilnym prefiksie promptu systemowego (co dodatkowo maksymalizuje trafienia w Prompt Cache!).
2. **Deterministyczne sensory (*Verification Loop*):** największą słabością autonomicznych agentów jest przedwczesna deklaracja sukcesu („poprawiłem błąd, wszystko działa!”), mimo że kod nie przechodzi nawet linterów albo zwraca błędny schemat JSON. Dobry harness **nigdy nie ufa deklaracji modelu** — po każdej edycji automatycznie uruchamia tanie, deterministyczne sensory (`ruff`, `mypy --strict`, `pytest`, walidator `Pydantic`, `sqlglot`), a zamiast 500 linii surowego wyjścia zwraca modelowi zwięzły, ustrukturyzowany komunikat błędu do poprawki.
3. **Zarządzanie budżetem kontekstu (*Context Budget*):** w 25-krokowej pętli każde kolejne wywołanie LLM wysyła całą dotychczasową historię. Jeśli 3 narzędzia po drodze zrzuciły po 15 KB logów, to każde z kolejnych 20 wywołań płaci ponownie za ten szum (koszt rośnie jak suma ciągu arytmetycznego $O(N^2)$!), a model zaczyna gubić pierwotny cel użytkownika.
4. **Izolacja wykonania i bezpieczny *rollback*:** agent pracujący na kodzie działa we własnym `git worktree` lub efemerycznym kontenerze (szczegóły w [Lekcji 3](03-pamiec-warstwowa-durable-execution-i-sandboxing.md)), dzięki czemu nieudany eksperyment da się cofnąć jedną komendą bez zniszczenia środowiska roboczego.

```mermaid
flowchart LR
    M["Model LLM (CPU)"] --> H["Harness (OS: budżet, sensory, narzędzia)"]
    H --> O["Tool Output Offloading (duże logi -> plik)"]
    H --> C["Context Compaction (streszczanie starych kroków)"]
    H --> P["Progressive Disclosure (ładowanie grup narzędzi)"]
    H --> S["Deterministyczne sensory (ruff / mypy / pytest)"]
    S -->|"zwięzły błąd naprawczy"| M
```

## 2. Trzy mechanizmy ochrony okna kontekstowego w długich pętlach

Aby długodziałający agent nie dławił się własną historią, w warstwie harnessu implementujemy trzy uzupełniające się techniki. Zwróć uwagę, że każda z nich działa na innym rodzaju „rozdmuchania” kontekstu:

### Mechanizm 1: Tool Output Offloading (zrzucanie dużych wyników na dysk)
Wyobraź sobie narzędzie `pobierz_logi` albo `sql_query`, które nagle zwraca 50 KB tekstu (~14 000 tokenów), bo zapytanie objęło cały tydzień logów Nginx. Jeśli włożysz te 50 KB prosto do wiadomości `role="tool"`:
- natychmiast marnujesz kilkanaście tysięcy tokenów w **każdym kolejnym** kroku pętli,
- w 95% przypadków agent potrzebuje z tego logu tylko ostatnich 15 linii z kodem `504 Gateway Timeout`!

**Rozwiązanie (`zrzuc_duzy_wynik_narzedzia`):** harness ustala twardy próg `max_znakow_inline` (np. 400–2 000 znaków). Wszystko powyżej progu zapisuje deterministycznie w katalogu roboczym sesji pod unikalną nazwą z hashem SHA-256 (`pobierz_logi_a1b2c3d4e5.txt`), a do historii modelu wstawia wyłącznie **lekki wskaźnik** zawierający początek, koniec, całkowitą liczbę znaków oraz wskazówkę do narzędzia `odczytaj_artefakt(sciezka, start, limit)`. Jeśli model naprawdę potrzebuje środka pliku, sam doczyta konkretny wycinek 500 znaków — a nie całe 50 KB.

### Mechanizm 2: Context Compaction (okresowe zwijanie historii przy zachowaniu Prompt Cache)
Pierwszy odruch wielu programistów na rosnącą historię to **przesuwane okno (*sliding window*)**: „zawsze trzymam tylko ostatnie 10 wiadomości, a najstarszą wyrzucam co turę”. W 2026 roku to **kosztowny błąd architektoniczny**! Dlaczego? Ponieważ **Prompt Caching** (Moduł 4) działa na zasadzie dokładnego dopasowania **prefiksu od pierwszego tokenu**. Wyrzucenie najstarszej wiadomości w każdej turze przesuwa wszystkie kolejne tokeny, co **unieważnia Prompt Cache w 100% przy każdym pojedynczym kroku pętli** — płacisz więc pełną stawkę wejściową zamiast 10% stawki cache!

**Rozwiązanie (`kompaktuj_historie_agenta`):** zamiast przesuwać okno w każdej turze, stosujesz **okresową kompakcję progową**:
1. Pozwalasz historii swobodnie rosnąć aż do ustalonego progu `limit_tokenow` (np. 40–60% budżetu sesji) — przez cały ten czas prefiks jest stabilny i korzystasz z **85–90% trafień w Prompt Cache**.
2. Dopiero po przekroczeniu progu wykonujesz pojedynczą kompakcję: najświeższy ogon (`zachowaj_ostatnie`, np. ostatnie 2–5 kluczowych kroków) zostawiasz **nienaruszony**, a wszystkie starsze kroki zwijasz do jednego ustrukturyzowanego wpisu `compaction_summary` (w produkcji podsumowanie może być generowane deterministycznie dla śladów narzędzi albo przez tani, szybki model z jawną instrukcją: zachowaj podjęte decyzje, zmodyfikowane pliki, ID błędów i otwarte hipotezy).
3. Po kompakcji znowu masz nowy, stabilny prefiks na kolejnych 10–15 kroków!

### Mechanizm 3: Progressive Disclosure (stopniowe odsłanianie narzędzi MCP)
W firmie produkcyjnej platforma AI bywa podłączona do 5–8 serwerów MCP (Postgres, GitHub, Jira, Slack, Stripe, Kubernetes, Datadog), co daje łącznie **50–80 narzędzi**. Wrzucenie wszystkich 60 pełnych definicji JSON Schema do pola `tools` w każdym wywołaniu API powoduje dwa poważne problemy:
- same definicje zjadają **8 000 – 15 000 tokenów wejściowych** jeszcze zanim padnie pierwsza litera pytania użytkownika,
- badania empiryczne pokazują, że powyżej ~20–30 narzędzi w jednym prompcie **spada precyzja wyboru właściwego narzędzia** (model myli podobnie nazwane funkcje z różnych domen).

**Rozwiązanie (`RejestrProgressiveDisclosure`):** zamiast wysyłać wszystkie schematy naraz, harness udostępnia agentowi najpierw **lekki katalog grup** (`pobierz_katalog_grup` — np. 1 linijka na narzędzie: `dane`, `kod`, `ops`), a pełne schematy JSON ładuje dopiero na żądanie (`zaladuj_schematy_dla_grup({"kod"})`) dla 1–2 grup faktycznie potrzebnych w bieżącym zadaniu. W praktyce tnie to narzut definicji narzędzi o **60–85%** i wyraźnie podnosi skuteczność *tool calling*.

## 3. Kompletny kod — omówienie i weryfikacja

Poniższy pakiet `01-harness-i-kompakcja` implementuje wszystkie trzy filary w czystym, ściśle typowanym Pythonie (`mypy --strict`, zero zewnętrznych SDK, gotowy do wpięcia przed wywołaniem dowolnego dostawcy z Modułu 4 lub agenta `PydanticAI` z Modułu 9):
- **`szacuj_tokeny`** — szybki, deterministyczny estymator (ok. 3,5 znaku/token dla polskiego i kodu) używany przez pętlę harnessu do decydowania o momencie kompakcji bez dodatkowych zapytań sieciowych.
- **`zrzuc_duzy_wynik_narzedzia`** — deterministyczny offloading z nazwą opartą na SHA-256 (identyczny log nie duplikuje plików na dysku).
- **`kompaktuj_historie_agenta`** — progowa kompakcja zwracająca krotkę `(nowa_historia, czy_wykonano)`, co pozwala łatwo emitować metrykę Prometheus/OTel `agent_compactions_total`.
- **`RejestrProgressiveDisclosure`** — dwustopniowy katalog narzędzi separujący skrócony spis od pełnych schematów JSON.

```toml
# plik: 01-harness-i-kompakcja/pyproject.toml
[project]
name = "m10-harness-i-kompakcja"
version = "0.1.0"
description = "Moduł 10, Lekcja 1: Harness Engineering, Tool Output Offloading, Context Compaction i Progressive Disclosure."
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
# plik: 01-harness-i-kompakcja/harness_kontekstu.py
"""Harness Engineering: Tool Output Offloading, Context Compaction i Progressive Disclosure."""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Literal


def szacuj_tokeny(tekst: str) -> int:
    if not tekst:
        return 0
    return max(1, math.ceil(len(tekst) / 3.5))


@dataclass(frozen=True, slots=True)
class ZdarzeniePetli:
    rola: Literal["user", "assistant", "tool", "compaction_summary"]
    tresc: str
    narzedzie: str | None = None


def zrzuc_duzy_wynik_narzedzia(
    wynik: str,
    katalog_artefaktow: Path,
    *,
    nazwa_narzedzia: str,
    max_znakow_inline: int = 400,
) -> str:
    """Offloading: duże wyniki narzędzi zapisuje jako artefakt zamiast zalewać okno kontekstu."""
    if len(wynik) <= max_znakow_inline:
        return wynik

    katalog_artefaktow.mkdir(parents=True, exist_ok=True)
    skrot = hashlib.sha256(wynik.encode("utf-8")).hexdigest()[:10]
    sciezka = katalog_artefaktow / f"{nazwa_narzedzia}_{skrot}.txt"
    sciezka.write_text(wynik, encoding="utf-8")

    poczatek = wynik[:160].replace("\n", " ")
    koniec = wynik[-120:].replace("\n", " ")
    return (
        f"[OFFLOADED_ARTIFACT path={sciezka.name} chars={len(wynik)}]\n"
        f"Początek: {poczatek}\n...\nKoniec: {koniec}\n"
        f"Użyj narzędzia `odczytaj_artefakt('{sciezka.name}', start, limit)` jeśli potrzebujesz "
        f"szczegółów."
    )


def kompaktuj_historie_agenta(
    historia: list[ZdarzeniePetli],
    *,
    limit_tokenow: int,
    zachowaj_ostatnie: int = 3,
) -> tuple[list[ZdarzeniePetli], bool]:
    """Kompakcja kontekstu: streszcza starsze tury narzędziowe, zachowując świeży ogon rozmowy."""
    suma_tokenow = sum(szacuj_tokeny(z.tresc) for z in historia)
    if suma_tokenow <= limit_tokenow or len(historia) <= zachowaj_ostatnie:
        return list(historia), False

    starsze = historia[:-zachowaj_ostatnie]
    swieze = historia[-zachowaj_ostatnie:]

    fakty: list[str] = []
    for z in starsze:
        etykieta = f"{z.rola}({z.narzedzie})" if z.narzedzie else z.rola
        skrot = z.tresc.replace("\n", " ")[:90]
        fakty.append(f"- {etykieta}: {skrot}")

    podsumowanie = ZdarzeniePetli(
        rola="compaction_summary",
        tresc=(
            f"[KOMPAKCJA {len(starsze)} starszych zdarzeń]\n"
            + "\n".join(fakty)
        ),
    )
    return [podsumowanie, *swieze], True


@dataclass(frozen=True, slots=True)
class DefinicjaNarzedziaSkrocona:
    nazwa: str
    grupa: str
    krotki_opis: str
    pelny_schemat_json: str


class RejestrProgressiveDisclosure:
    """Ładuje pełne schematy JSON narzędzi tylko dla aktywnej grupy (oszczędność 60-85% tokenów)."""

    def __init__(self, narzedzia: list[DefinicjaNarzedziaSkrocona]) -> None:
        self._narzedzia = narzedzia

    def pobierz_katalog_grup(self) -> dict[str, list[str]]:
        grupy: dict[str, list[str]] = {}
        for n in self._narzedzia:
            grupy.setdefault(n.grupa, []).append(f"{n.nazwa}: {n.krotki_opis}")
        return grupy

    def zaladuj_schematy_dla_grup(self, aktywne_grupy: set[str]) -> list[str]:
        return [n.pelny_schemat_json for n in self._narzedzia if n.grupa in aktywne_grupy]
```

```python
# plik: 01-harness-i-kompakcja/test_harness_kontekstu.py
"""Testy Harness Engineeringu: offloading, kompakcja kontekstu i progressive disclosure."""

from __future__ import annotations

from pathlib import Path

from harness_kontekstu import (
    DefinicjaNarzedziaSkrocona,
    RejestrProgressiveDisclosure,
    ZdarzeniePetli,
    kompaktuj_historie_agenta,
    szacuj_tokeny,
    zrzuc_duzy_wynik_narzedzia,
)


def test_offloading_zapisuje_duzy_log_do_pliku_i_chroni_kontekst(tmp_path: Path) -> None:
    ogromny_log = "2026-12-30 ERROR timeout\n" * 200  # ~5000 znaków
    wynik = zrzuc_duzy_wynik_narzedzia(
        ogromny_log,
        tmp_path / "artefakty",
        nazwa_narzedzia="pobierz_logi",
        max_znakow_inline=400,
    )
    assert "[OFFLOADED_ARTIFACT" in wynik
    assert len(wynik) < 500
    pliki = list((tmp_path / "artefakty").glob("pobierz_logi_*.txt"))
    assert len(pliki) == 1
    assert pliki[0].read_text(encoding="utf-8") == ogromny_log


def test_kompakcja_zmniejsza_zuzycie_tokenow_i_zachowuje_swieze_kroki() -> None:
    historia = [
        ZdarzeniePetli("user", "Zdiagnozuj błąd 504 w usłudze płatności."),
        ZdarzeniePetli("tool", "Krok 1: " + ("szczegóły logów " * 40), narzedzie="grep"),
        ZdarzeniePetli("tool", "Krok 2: " + ("konfiguracja proxy " * 40), narzedzie="read_file"),
        ZdarzeniePetli("assistant", "Znalazłem timeout 5s w nginx."),
        ZdarzeniePetli("tool", "pytest: 12 passed", narzedzie="run_tests"),
    ]
    przed = sum(szacuj_tokeny(z.tresc) for z in historia)
    po_kompakcji, wykonano = kompaktuj_historie_agenta(
        historia,
        limit_tokenow=200,
        zachowaj_ostatnie=2,
    )
    po = sum(szacuj_tokeny(z.tresc) for z in po_kompakcji)

    assert wykonano is True
    assert po < przed
    assert po_kompakcji[0].rola == "compaction_summary"
    assert po_kompakcji[-1].tresc == "pytest: 12 passed"
    assert po_kompakcji[-2].tresc == "Znalazłem timeout 5s w nginx."


def test_progressive_disclosure_laduje_tylko_potrzebne_schematy() -> None:
    rejestr = RejestrProgressiveDisclosure(
        [
            DefinicjaNarzedziaSkrocona(
                "sql_query", "dane", "Zapytanie SQL", '{"name":"sql_query"}'
            ),
            DefinicjaNarzedziaSkrocona("git_diff", "kod", "Diff w repo", '{"name":"git_diff"}'),
            DefinicjaNarzedziaSkrocona("jira_create", "ops", "Nowy ticket", '{"name":"jira"}'),
        ]
    )
    schematy = rejestr.zaladuj_schematy_dla_grup({"kod"})
    assert schematy == ['{"name":"git_diff"}']
    assert set(rejestr.pobierz_katalog_grup()) == {"dane", "kod", "ops"}
```

### Co dokładnie potwierdzają trzy testy powyżej

- `test_offloading_zapisuje_duzy_log_do_pliku_i_chroni_kontekst` weryfikuje, że 5 000-znakowy log zostaje skurczony w kontekście do < 500 znaków (ponad 10× mniej tokenów!), przy jednoczesnym bezstratnym zapisaniu 100% surowej treści na dysku.
- `test_kompakcja_zmniejsza_zuzycie_tokenow_i_zachowuje_swieze_kroki` dowodzi, że po przekroczeniu progu 200 tokenów najstarsze kroki trafiają do jednego rekordu `compaction_summary`, a dwa ostatnie kroki (`Znalazłem timeout 5s w nginx.` i `pytest: 12 passed`) pozostają nienaruszone, dzięki czemu agent nie traci bieżącego wątku.
- `test_progressive_disclosure_laduje_tylko_potrzebne_schematy` potwierdza, że aktywacja grupy `"kod"` wstrzykuje wyłącznie schemat `git_diff`, bez zaśmiecania kontekstu narzędziami SQL i Jira.

Szczegóły weryfikacji w [dzienniku weryfikacji](weryfikacja/01-harness-engineering-i-kompakcja-kontekstu.md).

## Ćwiczenia

1. **Odczyt fragmentu artefaktu z ochroną przed *path traversal*:** Napisz funkcję `odczytaj_artefakt(katalog: Path, nazwa_pliku: str, start: int = 0, limit: int = 500) -> str`, która blokuje próby wyjścia poza katalog artefaktów (`../etc/passwd`, symlinki) i bezpiecznie zwraca wycinek pliku.
2. **Kompakcja a Prompt Caching:** Wyjaśnij szczegółowo, dlaczego okresowa kompakcja (raz na 10–15 tur) drastycznie obniża rachunek za API względem przesuwanego okna (*sliding window*) usuwającego po 1 wiadomości w każdej turze.
3. **Pułapka utraty wymagań przy kompakcji:** Co się stanie, jeśli w bardzo długiej sesji (30 tur) w kroku 1 użytkownik podał krytyczne ograniczenie („nigdy nie usuwaj kolumny `legacy_id`”), a kompakcja zwinęła ten krok zbyt agresywnie do 90 znaków? Jak zabezpieczyć się przed taką utratą w produkcyjnym harnessie?

<details>
<summary>Rozwiązania referencyjne</summary>

1. **Bezpieczny odczyt artefaktu:**
   ```python
   def odczytaj_artefakt(katalog: Path, nazwa_pliku: str, start: int = 0, limit: int = 500) -> str:
       baza = katalog.resolve()
       cel = (baza / nazwa_pliku).resolve()
       if baza not in cel.parents:
           raise ValueError("Niedozwolona ścieżka artefaktu (path traversal).")
       return cel.read_text(encoding="utf-8")[start : start + limit]
   ```
   Użycie `.resolve()` na obu ścieżkach rozwiązuje zarówno `..`, jak i dowiązania symboliczne (*symlinks*), zanim sprawdzisz `baza not in cel.parents`.
2. **Kompakcja i Prompt Caching:**
   - Prompt Caching (Anthropic / OpenAI / Gemini) dopasowuje prefiks bajt-po-bajcie od początku promptu. Przesuwane okno zmienia najstarszą wiadomość w **każdej** kolejnej turze, więc za każdym razem unieważnia 100% cache i płacisz pełną stawkę wejściową. Okresowa kompakcja zmienia prefiks tylko raz na 10–15 tur, dzięki czemu pozostałe 9–14 wywołań trafia w cache (koszt ok. 10% stawki bazowej i znacznie niższe TTFT).
3. **Ochrona niezmienników (*pinned constraints*) przed kompakcją:**
   - W produkcyjnym harnessie pierwsza wiadomość użytkownika (pierwotny cel i niezmienniki) oraz reguły `AGENTS.md` są **przypięte (*pinned*)** i nigdy nie podlegają kompakcji — `kompaktuj_historie_agenta` zwija wyłącznie środkową część `historia[1:-zachowaj_ostatnie]`, a dodatkowo sekcja `compaction_summary` używa sztywnego schematu (np. `Cel`, `Niezmienniki`, `Zmodyfikowane pliki`, `Otwarte problemy`), aby krytyczne ograniczenia nie zaginęły.

</details>

## Ściągawka

| Technika Harness Engineering | Problem, który rozwiązuje | Efekt w produkcji |
| :--- | :--- | :--- |
| **Specyfikacja `AGENTS.md`** | Powtarzalne błędy stylu, komend i łamanie konwencji repozytorium | Deterministyczne reguły w stabilnym, cache'owanym prefiksie |
| **Tool Output Offloading** | Jeden duży wynik narzędzia (50 KB logów) zapycha całe okno | Stały, niski rozmiar historii + pełne dane dostępne na żądanie |
| **Context Compaction** | *Context Rot* i kwadratowy koszt $O(N^2)$ w pętlach 15–50 kroków | Zachowanie Prompt Cache między kompakcjami i świeżego ogona |
| **Progressive Disclosure** | 50+ narzędzi MCP w każdym prompcie zjada tokeny i myli model | Oszczędność 60–85% tokenów definicji i wyższa trafność wywołań |
| **Deterministyczne sensory** | Agent deklaruje „gotowe” mimo zepsutego kodu/JSON | `ruff` / `mypy` / `pytest` automatycznie weryfikują wynik przed zakończeniem |

## Podsumowanie

1. O skuteczności i koszcie produkcyjnego agenta decyduje nie tylko wybór modelu, lecz **Harness** — „system operacyjny” zarządzający pamięcią kontekstową, narzędziami i pętlą weryfikacji.
2. **Tool Output Offloading**, **okresowa Context Compaction** (przyjazna dla Prompt Cachingu) oraz **Progressive Disclosure** to trzy podstawowe techniki chroniące długodziałające pętle przed *Context Rot* i eksplozją rachunków.
3. Deterministyczne sensory (`ruff`, `mypy`, `pytest`, `Pydantic`) domykają pętlę zwrotną, zamieniając zgadywanie modelu w weryfikowalny proces inżynierski.

---

**Poprzednia lekcja:** [Moduł 9, Lekcja 3: Ten sam agent w `LangGraph`: trwały checkpointing (`SqliteSaver` / `PostgresSaver`) i `interrupt()` HITL](../09-mcp-pydanticai-langgraph/03-langgraph-pamiec-i-sandboxing.md) · **Następna lekcja:** [2. Orkiestracja wieloagentowa (subagenci, izolacja kontekstu, budżet) i protokół A2A](02-multi-agent-subagenci-i-protokol-a2a.md) · [Spis treści modułu](README.md) · [Spis treści serii](../README.md)
