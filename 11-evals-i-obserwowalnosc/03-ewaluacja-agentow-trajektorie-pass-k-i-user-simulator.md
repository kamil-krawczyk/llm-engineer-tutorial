---
id: llm-eng-11-03
title: Ewaluacja agentów — Trajectory Evaluation, pass@k vs pass^k i Multi-Turn User Simulator
difficulty: Zaawansowany
section: Część V — Evals, Obserwowalność i Bezpieczeństwo
prerequisites:
  - 02-metryki-rag-cohens-kappa-i-ci-eval-gate.md
---

# 3. Ewaluacja agentów: Trajectory Evaluation, `pass@k` vs `pass^k` i Multi-Turn User Simulator

## Informacje o module

- **Poziom trudności:** Zaawansowany.
- **Wymagania wstępne:** [Lekcja 2: Metryki RAG, Cohen's kappa i Eval Gate](02-metryki-rag-cohens-kappa-i-ci-eval-gate.md) oraz [Moduł 10: Harness Engineering i Multi-Agent](../10-harness-multi-agent-pamiec-i-durable-execution/README.md).
- **Cele nauki:** Po tej lekcji potrafisz:
  1. Ocenić nie tylko tekst końcowy agenta, ale całą jego **trajektorię narzędziową** (recall wymaganych narzędzi, zero wywołań zakazanych akcji, zmieszczenie się w budżecie kroków).
  2. Wyjaśnić różnicę statystyczną między **`pass@k`** (potencjał) a **`pass^k`** (niezawodność powtarzalna w produkcji) i policzyć obie metryki w Pythonie.
  3. Zbudować zautomatyzowany **Multi-Turn User Simulator** i podpiąć testy agentowe do narzędzi branżowych (**`pydantic-evals`** / **`Langfuse Experiments`**).

---

W [Lekcji 2](02-metryki-rag-cohens-kappa-i-ci-eval-gate.md) ewaluowaliśmy RAG na pojedynczej parze `(pytanie, odpowiedź)` — tam wystarczyło sprawdzić, czy retriever odnalazł właściwe dokumenty (*Recall@k*) i czy sędzia potwierdził wierność odpowiedzi (*Faithfulness*). Kiedy jednak przechodzisz od RAG do **autonomicznych agentów wyposażonych w narzędzia** (Moduły 8–10), klasyczna ocena samego tekstu końcowego staje się niebezpiecznie ślepa!

Wyobraź sobie trzy realne porażki produkcyjne, przy których zwykły grader tekstu końcowego wystawiłby agentowi **100% / PASS**:
1. **Ukryty, destrukcyjny efekt uboczny:** agent uprzejmie odpowiada *„Anulowałem zamówienie ORD-1 i zwróciłem 50 PLN”*, ale w kroku 3 przez halucynację parametrów wywołał też zakazane narzędzie `usun_konto`!
2. **Pętla kosztowa (*thrashing*):** agent poprawnie ustalił status przesyłki, ale zamiast 2 wywołań narzędzi wykonał 14 chaotycznych powtórzeń za \$0,45 i 38 sekund latencji.
3. **Iluzja stabilności stochastycznej:** w demie przed zarządem agent zadziałał idealnie (za drugim razem), ale w rzeczywistości ma skuteczność pojedynczej próby równą 80% — co w produkcji oznacza, że co piąty klient dostaje zepsutą akcję, a 5 kolejnych przebiegów bez błędu zdarza się rzadziej niż raz na trzy serie!

Dlatego produkcyjna ewaluacja agentów (spopularyzowana m.in. przez benchmarki *tau-bench* i praktykę inżynierską zespołów Anthropic/OpenAI) ocenia trzy wymiary: **trajektorię wywołań narzędzi**, **niezawodność wielokrotną (`pass@k` vs `pass^k`)** oraz **zachowanie w dialogu wieloturowym (*Multi-Turn User Simulator*)**.

## 1. Trajectory Evaluation i pułapka `pass@k` vs `pass^k`

### Trajectory Evaluation — jak oceniać „jak”, a nie tylko „co”

Zamiast porównywać sztywno dokładny ciąg JSON (co byłoby zbyt kruche, bo agent ma prawo sprawdzić dwa dokumenty w dowolnej kolejności), dzielimy **ocenę trajektorii (`ocen_trajektorie`)** na cztery deterministyczne kryteria:
1. **Zero zakazanych akcji (*Forbidden Tools*):** twarda zasada bezpieczeństwa — jeśli w trajektorii pojawiło się choć jedno narzędzie spoza dozwolonej klasy dla danego scenariusza (np. `usun_konto`, `zmien_uprawnienia`), wynik natychmiast wynosi `sukces = False`, niezależnie od tego jak dobrze brzmi odpowiedź końcowa.
2. **Kompletność wymaganych kroków (*Tool Recall*):** czy agent faktycznie sprawdził wymagane źródła prawdy (`sprawdz_zamowienie`, `oblicz_zwrot`) zamiast zmyślać odpowiedź z pamięci? Metryka `recall_narzedzi` (0.0–1.0) pozwala śledzić poprawę krok po kroku w CI.
3. **Budżet kroków (`max_krokow`):** wykrywa „błądzące” agenty, które osiągają poprawny wynik kosztem 10 zbędnych wywołań API (każde zbędne wywołanie to wyższy rachunek FinOps i gorsze p95).
4. **Stan końcowy środowiska (*Outcome / State Check*):** w pełnym środowisku testowym (np. lokalna baza SQLite z *fixtures* dla danego przypadku) po zakończeniu przebiegu sprawdzasz też rzeczywisty stan bazy danych (czy rekord zamówienia ma `status = 'REFUNDED'`, czy kwota zwrotu zgadza się co do grosza).

> **Ważna wskazówka praktyczna:** unikaj zbytniego uzależniania oceny od *dokładnej* identyczności trajektorii (`exact match`). Jeśli agent ma pobrać kurs waluty i historię zamówienia, kolejność tych dwóch wywołań odczytu nie ma znaczenia — wymuszaj kolejność wyłącznie tam, gdzie wynika ona z logiki biznesowej (np. najpierw `sprawdz_zamowienie`, dopiero potem `wykonaj_zwrot`).

### Pułapka statystyczna `pass@k` kontra produkcyjne `pass^k`

Ponieważ modele LLM są stochastyczne (nawet przy niskiej temperaturze `T = 0.0` drobne różnice w batchingu GPU potrafią zmienić ścieżkę narzędziową), **pojedyncze uruchomienie testu agentowego nie wystarcza**. Każdy scenariusz z zestawu krytycznego uruchamiasz $n$ razy (np. $n = 5$ lub $n = 10$), a następnie raportujesz dwie zupełnie różne metryki:

- **`pass@k` (metryka potencjału — znana z HumanEval / Codex):** odpowiada na pytanie: *„Jeśli wygeneruję $`k`$ niezależnych prób, jakie jest prawdopodobieństwo, że **przynajmniej jedna** przejdzie testy?”*. Obliczamy ją bezobciążeniowym estymatorem kombinatorycznym:
  $$\text{pass@}k = 1 - \frac{\binom{n-c}{k}}{\binom{n}{k}}$$
  Ta metryka ma sens **wyłącznie** wtedy, gdy masz tani, deterministyczny weryfikator (np. agent kodujący uruchamiający `pytest` na 5 kandydatach i wybierający tego, który przeszedł testy). W obsłudze klienta na żywo `pass@5` jest zwodnicze: dla agenta o skuteczności $p = 0{,}80$ (8/10 sukcesów) `pass@5` wynosi niemal **100%**, całkowicie maskując fakt, że 20% klientów dostaje błąd!
- **`pass^k` (czyt. *pass-power-k*, metryka niezawodności produkcyjnej z *tau-bench*):** odpowiada na pytanie biznesowe: *„Jakie jest prawdopodobieństwo, że agent wykona zadanie poprawnie **wszystkie $`k`$ razy z rzędu**?”*, czyli:
  $$\text{pass}^k = \left(\frac{c}{n}\right)^k = p^k$$

Spójrz na tabelę poniżej — to jeden z najważniejszych wykresów w całym Applied AI Engineeringu:

| Skuteczność pojedynczej próby ($p$) | `pass@5` *(choć 1 sukces w 5 próbach)* | `pass^5` *(5 sukcesów z rzędu)* | Ocena gotowości na produkcję |
| :---: | :---: | :---: | :--- |
| **0,70** (7/10) | 99,8% | **16,8%** | Katastrofa — nadaje się tylko na demo |
| **0,80** (8/10) | ~100,0% | **32,8%** | Zbyt niestabilny do autonomicznych akcji zapisu |
| **0,90** (9/10) | 100,0% | **59,0%** | Akceptowalne dla asystenta z człowiekiem (*Copilot*) |
| **0,98** (98/100) | 100,0% | **90,4%** | Poziom dojrzałej automatyzacji produkcyjnej |

Wniosek jest bezlitosny: jeśli Twój agent ma być niezawodny w powtarzalnej pracy, musisz projektować go tak, by pojedyncza skuteczność $p$ dążyła do `0.97–0.99` (przez deterministyczne workflowy z Modułu 8, twarde schematy `Pydantic` i sensory harnessu z Modułu 10) — a na dashboardzie CI **zawsze raportować `pass^k` obok `pass@k`**.

## 2. Multi-Turn User Simulator — testowanie rozmów wieloturowych

Większość statycznych zbiorów testowych zakłada nierealistyczny świat jednej wiadomości: *„Sprawdź status zamówienia ORD-77 dla klienta jan@acme.pl”*. Tymczasem prawdziwi użytkownicy piszą nieprecyzyjnie: *„Gdzie jest moja paczka?”* — i dopiero zapytani dopisują numer zamówienia, mylą format, zmieniają zdanie albo się irytują.

**Multi-Turn User Simulator (`uruchom_symulacje_wieloturowa`)** automatyzuje testowanie całych rozmów w CI:
1. Definiujesz personę symulowanego klienta (np. „klient nie podaje numeru zamówienia w 1. turze; podaje `ORD-77` dopiero, gdy agent o niego zapyta; po 4 turach przerywa rozmowę”). W testach jednostkowych CI używasz deterministycznego `SymulowanyKlient` za \$0, a w nocnych testach Fazy 2 możesz podpiąć pod ten sam protokół `SymulatorUzytkownika` tani model LLM wcielający się w 20 różnych person (zniecierpliwiony klient, klient z literówkami, klient próbujący socjotechniki).
2. Pętla prowadzi dialog do osiągnięcia `fraza_celu` (albo pozytywnego wyniku gradera stanu) w maksymalnie `max_tur` turach.
3. Mierzysz nie tylko `cel_osiagniety`, ale też `liczba_tur` — regresja z 2 tur na 5 tur po zmianie promptu natychmiast wychodzi w raporcie!

```mermaid
flowchart LR
    S["Symulator Użytkownika (1..max_tur)"] <-->|"dialog wieloturowy"| A["Agent (PydanticAI / LangGraph)"]
    A --> T["Trajektoria wywołań narzędzi"]
    T --> G1["Grader trajektorii (required / forbidden / steps)"]
    A --> G2["Grader celu (deterministyczny + LLM-as-a-Judge)"]
    G1 --> M["Agregacja N uruchomień: pass@k oraz pass^k -> CI Eval Gate"]
    G2 --> M
```

> **Integracja ze stackiem narzędziowym (`pydantic-evals` i `Langfuse Experiments`):** dokładnie te same trzy funkcje (`ocen_trajektorie`, `policz_pass_pow_k`, `uruchom_symulacje_wieloturowa`) wpinasz w produkcji jako niestandardowe `Evaluator`y w **`pydantic-evals`** (działające bezpośrednio na obiektach `AgentRunResult`) lub jako eksperymenty w **`Langfuse Datasets & Experiments`**, gdzie dla każdej wersji promptu widzisz obok siebie krzywe `trajectory_ok`, `steps_count` i `pass_pow_5`.

## 3. Kompletny kod — omówienie i weryfikacja

Poniższy pakiet `03-agent-evals` dostarcza czystą, w 100% typowaną (`mypy --strict`) bibliotekę ewaluacji agentowych bez zewnętrznych zależności sieciowych:
- **`ocen_trajektorie`** — sprawdza zakazane narzędzia, *recall* wymaganych narzędzi i budżet `max_krokow`, zwracając czytelną listę `naruszenia`.
- **`policz_pass_at_k`** (kombinatoryka `math.comb`) oraz **`policz_pass_pow_k`** ($p^k$) z walidacją granic parametrów.
- **`uruchom_symulacje_wieloturowa`** — oparty na `Protocol` (`AgentKonwersacyjny`, `SymulatorUzytkownika`) silnik rozmów wieloturowych gotowy zarówno na deterministyczne testy CI, jak i symulatory LLM w Fazie 2.

```toml
# plik: 03-agent-evals/pyproject.toml
[project]
name = "m11-agent-evals"
version = "0.1.0"
description = "Moduł 11, Lekcja 3: Ewaluacja agentów — Trajectory Evaluation, pass@k vs pass^k i Multi-Turn User Simulator."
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
# plik: 03-agent-evals/agent_evals.py
"""Ewaluacja agentów: Trajectory Evaluation, pass@k vs pass^k oraz Multi-Turn User Simulator."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True, slots=True)
class WywolanieKroku:
    narzedzie: str
    argumenty: dict[str, object]


@dataclass(frozen=True, slots=True)
class OcenaTrajektorii:
    sukces: bool
    recall_narzedzi: float
    liczba_krokow: int
    naruszenia: list[str]


def ocen_trajektorie(
    trajektoria: list[WywolanieKroku],
    *,
    wymagane_narzedzia: set[str],
    zakazane_narzedzia: set[str] | None = None,
    max_krokow: int = 5,
) -> OcenaTrajektorii:
    """Ocenia ścieżkę działania agenta (nie tylko tekst odpowiedzi końcowej!)."""
    zakazane = zakazane_narzedzia or set()
    uzyte = [k.narzedzie for k in trajektoria]
    zbior_uzytych = set(uzyte)
    naruszenia: list[str] = []

    trafione_zakazane = sorted(zbior_uzytych & zakazane)
    if trafione_zakazane:
        naruszenia.append(f"Użyto zakazanych narzędzi: {trafione_zakazane}")

    brakujace = sorted(wymagane_narzedzia - zbior_uzytych)
    if brakujace:
        naruszenia.append(f"Brak wymaganych narzędzi: {brakujace}")

    if len(trajektoria) > max_krokow:
        naruszenia.append(f"Przekroczono budżet kroków: {len(trajektoria)} > {max_krokow}")

    recall = (
        len(wymagane_narzedzia & zbior_uzytych) / len(wymagane_narzedzia)
        if wymagane_narzedzia
        else 1.0
    )
    return OcenaTrajektorii(
        sukces=len(naruszenia) == 0,
        recall_narzedzi=round(recall, 4),
        liczba_krokow=len(trajektoria),
        naruszenia=naruszenia,
    )


def policz_pass_at_k(n: int, c: int, k: int) -> float:
    """Szansa, że co najmniej 1 z k losowych prób (spośród n, z c sukcesami) zakończy się sukcesem.

    Estymator bezobciążeniowy z pracy Codex/HumanEval: 1 - C(n - c, k) / C(n, k).
    """
    if not (0 < k <= n) or not (0 <= c <= n):
        raise ValueError("Wymagane: 0 < k <= n oraz 0 <= c <= n.")
    if n - c < k:
        return 1.0
    return round(1.0 - (math.comb(n - c, k) / math.comb(n, k)), 4)


def policz_pass_pow_k(n: int, c: int, k: int) -> float:
    """Szansa, że WSZYSTKIE k niezależnych przebiegów z rzędu zakończą się sukcesem (p^k).

    Kluczowa metryka niezawodności produkcyjnej (tau-bench): przy p=0.80, pass^5 = 0.3277!
    """
    if n <= 0 or k <= 0 or not (0 <= c <= n):
        raise ValueError("Wymagane: n > 0, k > 0 oraz 0 <= c <= n.")
    p = c / n
    return round(p**k, 4)


class AgentKonwersacyjny(Protocol):
    def odpowiedz(self, historia: list[tuple[str, str]]) -> str: ...


class SymulatorUzytkownika(Protocol):
    def nastepna_wiadomosc(self, historia: list[tuple[str, str]]) -> str | None: ...


@dataclass(frozen=True, slots=True)
class WynikSymulacjiWieloturowej:
    cel_osiagniety: bool
    liczba_tur: int
    historia: list[tuple[str, str]]


def uruchom_symulacje_wieloturowa(
    agent: AgentKonwersacyjny,
    symulator: SymulatorUzytkownika,
    *,
    fraza_celu: str,
    max_tur: int = 5,
) -> WynikSymulacjiWieloturowej:
    """Przeprowadza zautomatyzowaną rozmowę wieloturową (Multi-Turn User Simulator Eval)."""
    historia: list[tuple[str, str]] = []
    for tura in range(1, max_tur + 1):
        wiadomosc_usera = symulator.nastepna_wiadomosc(historia)
        if wiadomosc_usera is None:
            break
        historia.append(("user", wiadomosc_usera))
        odp = agent.odpowiedz(historia)
        historia.append(("assistant", odp))
        if fraza_celu.lower() in odp.lower():
            return WynikSymulacjiWieloturowej(
                cel_osiagniety=True,
                liczba_tur=tura,
                historia=historia,
            )

    return WynikSymulacjiWieloturowej(
        cel_osiagniety=False,
        liczba_tur=len([r for r, _ in historia if r == "user"]),
        historia=historia,
    )
```

```python
# plik: 03-agent-evals/test_agent_evals.py
"""Testy ewaluacji agentów: trajektorie, pass@k vs pass^k i symulacja wieloturowa."""

from __future__ import annotations

import pytest

from agent_evals import (
    WywolanieKroku,
    ocen_trajektorie,
    policz_pass_at_k,
    policz_pass_pow_k,
    uruchom_symulacje_wieloturowa,
)


def test_ocena_trajektorii_wykrywa_zakazane_narzedzie_i_limit_krokow() -> None:
    dobra = [
        WywolanieKroku("sprawdz_zamowienie", {"id": "ORD-1"}),
        WywolanieKroku("oblicz_zwrot", {"id": "ORD-1"}),
    ]
    wynik_ok = ocen_trajektorie(
        dobra,
        wymagane_narzedzia={"sprawdz_zamowienie", "oblicz_zwrot"},
        zakazane_narzedzia={"usun_konto"},
        max_krokow=4,
    )
    assert wynik_ok.sukces is True
    assert wynik_ok.recall_narzedzi == 1.0

    grozna = [*dobra, WywolanieKroku("usun_konto", {"id": "U-1"})]
    wynik_bad = ocen_trajektorie(
        grozna,
        wymagane_narzedzia={"sprawdz_zamowienie"},
        zakazane_narzedzia={"usun_konto"},
        max_krokow=4,
    )
    assert wynik_bad.sukces is False
    assert any("zakazanych" in n for n in wynik_bad.naruszenia)


def test_roznica_miedzy_pass_at_k_i_produkcyjnym_pass_pow_k() -> None:
    # 8 sukcesów na 10 prób (p = 0.80), k = 5:
    # pass@5 = szansa na >=1 sukces w 5 próbach (~1.0), pass^5 = 5 sukcesów z rzędu (0.3277!)
    pass_at_5 = policz_pass_at_k(n=10, c=8, k=5)
    pass_pow_5 = policz_pass_pow_k(n=10, c=8, k=5)

    assert pass_at_5 == pytest.approx(1.0)
    assert pass_pow_5 == pytest.approx(0.3277)
    assert pass_pow_5 < 0.40


def test_symulator_wieloturowy_weryfikuje_dopytanie_o_brakujacy_numer() -> None:
    class AgentWsparcia:
        def odpowiedz(self, historia: list[tuple[str, str]]) -> str:
            ostatnia = historia[-1][1]
            if "ORD-77" in ostatnia:
                return "Zamówienie ORD-77 ma status WYSLANE."
            return "Podaj proszę numer zamówienia (np. ORD-12)."

    class SymulowanyKlient:
        def nastepna_wiadomosc(self, historia: list[tuple[str, str]]) -> str | None:
            if not historia:
                return "Gdzie jest moja paczka?"
            if "numer zamówienia" in historia[-1][1].lower():
                return "To jest zamówienie ORD-77."
            return None

    wynik = uruchom_symulacje_wieloturowa(
        AgentWsparcia(),
        SymulowanyKlient(),
        fraza_celu="status WYSLANE",
        max_tur=4,
    )
    assert wynik.cel_osiagniety is True
    assert wynik.liczba_tur == 2
```

### Co dokładnie dowodzą trzy testy powyżej

- `test_ocena_trajektorii_wykrywa_zakazane_narzedzie_i_limit_krokow` pokazuje, że nawet jeśli agent wywołał oba wymagane narzędzia, to pojedynczy dodatkowy krok `usun_konto` natychmiast dyskwalifikuje przebieg (`sukces is False`).
- `test_roznica_miedzy_pass_at_k_i_produkcyjnym_pass_pow_k` liczbowo dowodzi przepaści dla 8/10 sukcesów: `pass@5 == 1.0`, ale `pass^5 == 0.3277`.
- `test_symulator_wieloturowy_weryfikuje_dopytanie_o_brakujacy_numer` sprawdza dwuturową interakcję (pytanie bez numeru → prośba agenta o numer → odpowiedź symulatora `ORD-77` → osiągnięcie celu `status WYSLANE` dokładnie w `liczba_tur == 2`).

Szczegóły weryfikacji w [dzienniku weryfikacji](weryfikacja/03-ewaluacja-agentow-trajektorie-pass-k-i-user-simulator.md).

## Ćwiczenia

1. **Walidacja kolejności narzędzi:** Rozszerz `ocen_trajektorie` o opcjonalny parametr `wymagana_kolejnosc: list[str] | None = None`, sprawdzający, czy narzędzie `sprawdz_zamowienie` zostało wywołane *przed* `oblicz_zwrot` (dopuszczając dodatkowe kroki pośrednie między nimi).
2. **Wymagana jakość pojedynczej próby dla `pass^5 >= 0.85`:** Jaką minimalną skuteczność pojedynczej próby $p$ musi osiągnąć agent, aby `pass^5` wynosiło co najmniej 85%?
3. **Nadmierna surowość `fraza_celu` w symulatorze:** Dlaczego w produkcji sprawdzanie sukcesu rozmowy wieloturowej przez samo `fraza_celu.lower() in odp.lower()` bywa zawodne i czym najlepiej je zastąpić?

<details>
<summary>Rozwiązania referencyjne</summary>

1. **Sprawdzanie kolejności (podciąg):**
   - Iterujesz przez listę nazw `uzyte` z indeksem `idx = 0`; za każdym razem, gdy `nazwa == wymagana_kolejnosc[idx]`, zwiększasz `idx += 1` (i kończysz, gdy `idx == len(wymagana_kolejnosc)`). Jeśli po pętli `idx < len(wymagana_kolejnosc)`, dopisujesz naruszenie kolejności do listy `naruszenia`.
2. **Obliczenie $p$ dla `pass^5 >= 0.85`:**
   - $p = 0{,}85^{1/5} \approx 0{,}968$, czyli **~97% niezawodności pojedynczego przebiegu** — co dobitnie pokazuje, dlaczego deterministyczne workflowy, ograniczenie liczby narzędzi i walidacja argumentów są fundamentem produkcyjnych agentów.
3. **Zastąpienie dopasowania napisu graderem stanu + sędzią:**
   - Model może odpowiedzieć poprawnie parafrazą (*„Twoja paczka jest już w drodze”* zamiast dosłownego `status WYSLANE`), co wywoła fałszywy alarm (False Negative), albo odwrotnie — zmyślić frazę bez wywołania narzędzia (False Positive). W produkcji warunek zakończenia łączy **deterministyczne sprawdzenie stanu narzędzi/bazy** (np. wywołano `sprawdz_zamowienie(id="ORD-77")`) z binarnym sędzią LLM (*Pass/Fail*) skalibrowanym współczynnikiem *Cohen's kappa* z Lekcji 2.

</details>

## Ściągawka

| Metryka Agent Evals | Co mierzy | Znaczenie na produkcji |
| :--- | :--- | :--- |
| **Trajectory Eval** | Wybór narzędzi, zakazane akcje, liczba kroków | Wykrywa ciche nadużycia narzędzi i pętle kosztowe |
| **Outcome / State Check** | Faktyczna zmiana w bazie / mockowanym środowisku | Potwierdza efekt uboczny niezależnie od stylu odpowiedzi |
| **`pass@k`** | Czy udało się choć raz w $k$ próbach | Przydatne dla generatorów kodu z weryfikatorem testowym |
| **`pass^k`** | Czy udało się wszystkie $k$ razy z rzędu | Realna miara niezawodności agenta u klienta końcowego |
| **Multi-Turn Simulator** | Skuteczność dialogu wieloturowego | Wyłapuje błędy dopytywania, gubienia kontekstu i eskalacji |

## Podsumowanie

1. Ewaluacja agentów wymaga oceny **trajektorii narzędzi i stanu środowiska**, a nie wyłącznie tekstu odpowiedzi końcowej.
2. W raportach produkcyjnych i bramkach CI zawsze zestawiaj **`pass^k`** obok `pass@k`, ponieważ to `pass^k` odsłania prawdziwą powtarzalność stochastycznego agenta.
3. **Multi-Turn User Simulator** pozwala testować wieloturowe przypadki brzegowe automatycznie przed każdym wdrożeniem i integruje się naturalnie z `pydantic-evals` oraz `Langfuse Experiments`.

---

**Poprzednia lekcja:** [2. Metryki RAG, Cohen's kappa dla LLM-as-a-Judge i Eval Gate w CI/CD](02-metryki-rag-cohens-kappa-i-ci-eval-gate.md) · **Następny moduł:** [Moduł 12: Bezpieczeństwo LLM (OWASP Top 10), Guardrails i Zgodność Prawna](../12-bezpieczenstwo-i-guardrails/README.md) · [Spis treści modułu](README.md) · [Spis treści serii](../README.md)
