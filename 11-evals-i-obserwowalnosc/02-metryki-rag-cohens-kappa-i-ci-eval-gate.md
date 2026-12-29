---
id: 09-02-metryki-rag-cohens-kappa-i-ci-eval-gate
title: Metryki RAG, Cohen's kappa dla LLM-as-a-Judge i Eval Gate w CI/CD
difficulty: zaawansowany
section: Część V — Evals, Obserwowalność i Bezpieczeństwo
prerequisites:
  - 11-evals-i-obserwowalnosc/01-tracing-opentelemetry-langfuse-i-error-analysis.md
---

# 2. Metryki RAG, Cohen's kappa dla LLM-as-a-Judge i Eval Gate w CI/CD

## Informacje o module

- **Poziom trudności:** zaawansowany.
- **Wymagania wstępne:** [Lekcja 1: Tracing OpenTelemetry, Langfuse i Error Analysis](01-tracing-opentelemetry-langfuse-i-error-analysis.md). Nie musisz korzystać z gotowych płatnych platform ewaluacyjnych — każdą metrykę zaimplementujesz najpierw w czystym Pythonie.
- **Cele nauki:** po tej lekcji będziesz potrafić:
  1. Dobrać właściwą warstwę oceny (grader deterministyczny, metryki wyszukiwania RAG, kalibrowany *LLM-as-a-Judge*) do konkretnego typu błędu.
  2. Zaimplementować z ręki `Recall@k`, `MRR` oraz współczynnik zgodności **Cohen's kappa** i zdemaskować „leniwego” sędziego AI przy niezbalansowanym zbiorze.
  3. Zbudować bramkę jakościową **CI/CD Eval Gate** (w Pythonie oraz jako workflow GitHub Actions), która blokuje Pull Request przy regresji jakości albo niekontrolowanym skoku kosztu tokenów.

Wyobraź sobie piątkowe popołudnie w zespole pracującym nad firmowym asystentem RAG. Jeden z programistów skraca prompt systemowy o 300 tokenów, aby oszczędzić na kosztach API, i dorzuca nowy warunek formatowania odpowiedzi. Testy jednostkowe w `pytest` przechodzą na zielono w 1,2 sekundy, bo sprawdzają tylko czy aplikacja nie rzuca wyjątku i zwraca poprawny JSON. Zmiana trafia na produkcję, a w poniedziałek dział wsparcia zgłasza, że asystent przestał cytować numery paragrafów i w co czwartej odpowiedzi zgaduje terminy wypowiedzenia zamiast przyznać, że nie ma ich w bazie wiedzy.

To jest dokładnie moment, w którym klasyczne testy jednostkowe przestają wystarczać. W systemach probabilistycznych oprócz testów poprawności kodu potrzebujesz **ewaluacji** (ang. *Evals*) wpiętych w potok CI/CD jako twarda bramka (*Eval Gate*). Zanim jednak uruchomisz jakikolwiek framework typu Ragas, DeepEval czy Promptfoo, musisz rozumieć matematykę metryk, które stoją za kolorowymi słupkami — w przeciwnym razie bardzo łatwo uwierzyć w sędziego AI, który ma 90% „zgodności z człowiekiem”, ale w rzeczywistości jest równie użyteczny jak rzut monetą.

## 1. Hierarchia graderów i metryki RAG z ręki

Profesjonalny system ewaluacji jest zawsze **warstwowy**, a nie oparty w całości na jednym wielkim prompcie „oceń tę odpowiedź w skali 1–5”. Na samym dole piramidy stoją **gradery deterministyczne** (koszt \$0, czas < 1 ms, 100% powtarzalności): walidacja schematu `Pydantic v2`, sprawdzenie czy odpowiedź zawiera wymagane cytowania `[1]`, weryfikacja AST zapytania SQL w `sqlglot` albo test, czy w odpowiedzi nie wyciekł żaden numer PESEL. Jeśli błąd da się wykryć deterministycznym kodem w Pythonie, użycie modelu LLM jako sędziego jest marnotrawstwem pieniędzy i źródłem szumu.

Drugą warstwę w systemach RAG tworzą **metryki wyszukiwania** (ang. *retrieval metrics*), które oceniają wyszukiwarkę i reranker całkowicie w oderwaniu od modelu generującego odpowiedź. Dwie najważniejsze to **`Recall@k`** oraz **`MRR`** (*Mean Reciprocal Rank*). `Recall@k` mierzy, jaki ułamek wszystkich oczekiwanych dokumentów źródłowych dla danego pytania znalazł się w pierwszych `k` wynikach zwróconych przez wyszukiwarkę. Jeśli na pytanie potrzebne są dwa dokumenty (`d2` i `d4`), a w Top-3 pojawił się tylko `d2`, to `Recall@3 = 0,5`. Metryka `Recall@k` jest jednak ślepa na kolejność wewnątrz Top-K — nie rozróżnia, czy właściwy dokument był na 1., czy na 5. miejscu. Tę lukę domyka `MRR`, który dla każdego zapytania bierze odwrotność pozycji pierwszego trafnego dokumentu (`1/1 = 1,0` dla pierwszej pozycji, `1/2 = 0,5` dla drugiej, `1/5 = 0,2` dla piątej, `0,0` przy braku trafienia) i uśrednia wynik po całym zbiorze. Ponieważ modele LLM silniej zwracają uwagę na początek kontekstu (zjawisko *lost in the middle*), wyższy `MRR` bezpośrednio przekłada się na mniejszą liczbę halucynacji.

Dopiero trzecią warstwę stanowią **metryki generacji** oceniane przez skalibrowanego sędziego AI (*LLM-as-a-Judge*): przede wszystkim **`Faithfulness`** (wierność — czy każde twierdzenie w odpowiedzi wynika wyłącznie z dostarczonych dokumentów, bez dopowiadania wiedzy spoza kontekstu) oraz **`Answer Relevance`** (adekwatność — czy odpowiedź faktycznie odpowiada na pytanie użytkownika, a nie jest poprawnym merytorycznie streszczeniem nie na temat).

## 2. Implementacja silnika metryk i bramki CI/CD

Spójrz na poniższy plik [eval_gate.py](code/02-evals-i-ci-gate/eval_gate.py). W niecałych stu linijkach czystego Pythona z pełnym typowaniem `mypy --strict` zaimplementowaliśmy wszystkie trzy kluczowe miary (`policz_recall_at_k`, `policz_mrr`, `policz_cohens_kappa`) oraz deterministyczną bramkę `ocen_bramke_ci`, która porównuje wynik kandydata z zapisanym wynikiem bazowym (*baseline*).

```python
# plik: 02-evals-i-ci-gate/eval_gate.py
"""Silnik ewaluacji: Recall@k, MRR, Cohen's kappa dla LLM-as-a-Judge oraz bramka CI/CD."""

from __future__ import annotations

from dataclasses import dataclass


def policz_recall_at_k(zwrocone_ids: list[str], oczekiwane_ids: set[str], k: int) -> float:
    """Odsetek oczekiwanych dokumentów obecnych w Top-K wyników wyszukiwania."""
    if k <= 0:
        raise ValueError("Parametr k musi być dodatni.")
    if not oczekiwane_ids:
        return 1.0
    trafione = len(set(zwrocone_ids[:k]) & oczekiwane_ids)
    return trafione / len(oczekiwane_ids)


def policz_mrr(listy_zwrocone: list[list[str]], listy_oczekiwane: list[set[str]]) -> float:
    """Mean Reciprocal Rank: średnia z 1/pozycja pierwszego trafnego dokumentu."""
    if len(listy_zwrocone) != len(listy_oczekiwane) or not listy_zwrocone:
        raise ValueError("Listy zapytań muszą być równej, niezerowej długości.")

    suma_rr = 0.0
    for zwrocone, oczekiwane in zip(listy_zwrocone, listy_oczekiwane, strict=True):
        rr = 0.0
        for pozycja, doc_id in enumerate(zwrocone, start=1):
            if doc_id in oczekiwane:
                rr = 1.0 / pozycja
                break
        suma_rr += rr
    return suma_rr / len(listy_zwrocone)


def policz_cohens_kappa(oceny_czlowieka: list[bool], oceny_sedziego: list[bool]) -> float:
    """Liczy współczynnik zgodności Cohen's kappa korygowany o przypadkową zbieżność.

    Wzór: kappa = (p_o - p_e) / (1 - p_e).
    Wartość >= 0.70 oznacza dobrze skalibrowanego sędziego LLM-as-a-Judge.
    """
    if len(oceny_czlowieka) != len(oceny_sedziego) or not oceny_czlowieka:
        raise ValueError("Listy ocen muszą mieć tę samą, niezerową długość.")

    n = len(oceny_czlowieka)
    zgodne = sum(1 for a, b in zip(oceny_czlowieka, oceny_sedziego, strict=True) if a == b)
    p_o = zgodne / n

    p_h_true = sum(1 for a in oceny_czlowieka if a) / n
    p_j_true = sum(1 for b in oceny_sedziego if b) / n
    p_e = p_h_true * p_j_true + (1.0 - p_h_true) * (1.0 - p_j_true)

    if p_e == 1.0:
        return 1.0 if p_o == 1.0 else 0.0
    return round((p_o - p_e) / (1.0 - p_e), 4)


@dataclass(frozen=True, slots=True)
class WynikPrzebieguEval:
    wersja_promptu: str
    pass_rate: float
    recall_at_5: float
    sredni_koszt_usd: float


@dataclass(frozen=True, slots=True)
class DecyzjaBramkiCI:
    przepuszczono: bool
    powody_blokady: list[str]


def ocen_bramke_ci(
    baseline: WynikPrzebieguEval,
    kandydat: WynikPrzebieguEval,
    *,
    max_spadek_pass_rate: float = 0.02,
    max_spadek_recall: float = 0.03,
    max_wzrost_kosztu_mnoznik: float = 1.25,
) -> DecyzjaBramkiCI:
    """Bramka CI/CD blokująca wdrożenie przy regresji jakości lub skoku kosztu."""
    powody: list[str] = []

    if kandydat.pass_rate < baseline.pass_rate - max_spadek_pass_rate:
        powody.append(
            f"Regresja pass_rate: {kandydat.pass_rate:.3f} < "
            f"{baseline.pass_rate - max_spadek_pass_rate:.3f} (baseline {baseline.pass_rate:.3f})."
        )
    if kandydat.recall_at_5 < baseline.recall_at_5 - max_spadek_recall:
        powody.append(
            f"Regresja Recall@5: {kandydat.recall_at_5:.3f} < "
            f"{baseline.recall_at_5 - max_spadek_recall:.3f}."
        )
    if kandydat.sredni_koszt_usd > baseline.sredni_koszt_usd * max_wzrost_kosztu_mnoznik:
        powody.append(
            f"Wzrost kosztu przekracza limit {max_wzrost_kosztu_mnoznik:.2f}x: "
            f"${kandydat.sredni_koszt_usd:.4f} vs baseline ${baseline.sredni_koszt_usd:.4f}."
        )

    return DecyzjaBramkiCI(przepuszczono=len(powody) == 0, powody_blokady=powody)
```

## 3. LLM-as-a-Judge, biasy i kalibracja Cohen's kappa

Kiedy musisz ocenić cechy semantyczne (np. czy odpowiedź jest wierna dokumentom, czy nie ma halucynacji), używasz drugiego modelu LLM jako automatycznego sędziego (*LLM-as-a-Judge*). Taki sędzia nie jest jednak obiektywną wyrocznią — cierpi na dobrze udokumentowane obciążenia systematyczne (*biases*), które bez kontroli potrafią całkowicie wypaczyć wyniki eksperymentów:

- **Position bias (obciążenie pozycją):** gdy prosisz sędziego o porównanie odpowiedzi A i B, modele częściej faworyzują odpowiedź podaną jako pierwszą. Rozwiązaniem w ewaluacji parowej jest uruchomienie porównania dwukrotnie w zamienionej kolejności `(A, B)` oraz `(B, A)` i zaliczenie wygranej tylko wtedy, gdy werdykt jest spójny.
- **Verbosity bias (obciążenie długością):** sędziowie AI systematycznie dają wyższe oceny odpowiedziom dłuższym, ustrukturyzowanym w punktory, nawet jeśli zawierają one lanie wody albo subtelne błędy.
- **Self-preference bias (faworyzowanie własnej rodziny):** model oceniający odpowiedzi wygenerowane przez tę samą rodzinę modeli bywa dla nich łagodniejszy niż dla konkurencji. Dlatego dobrą praktyką jest ocenianie odpowiedzi taniego modelu (np. Flash/Mini) silniejszym sędzią innej rodziny oraz stosowanie **binarnej rubryki `PASS` / `FAIL`** z wymuszonym polem uzasadnienia (`reasoning`) przed decyzją — zamiast rozmytej skali 1–5.

Najważniejsza zasada inżynierska brzmi: **nigdy nie wdrażaj sędziego LLM bez zmierzenia jego zgodności z człowiekiem na próbie kalibracyjnej** (np. 50 przykładów ocenionych ręcznie przez eksperta domenowego). Dlaczego zwykła dokładność (*accuracy*, czyli procent zgodnych ocen) jest tu pułapką? Policzmy konkretny przykład liczbowy.

Załóżmy, że twój system działa już całkiem dobrze i 90 z 100 odpowiedzi na zbiorze kalibracyjnym jest poprawnych (`True`), a tylko 10 zawiera błąd (`False`). Wyobraź sobie „leniwego” sędziego (albo źle napisany prompt sędziego), który **zawsze** zwraca `True`, w ogóle nie czytając odpowiedzi. Jego zwykła dokładność `p_o` wynosi `90 / 100 = 90%` — wygląda rewelacyjnie na slajdzie dla zarządu, a w praktyce sędzia przepuszcza 100% halucynacji na produkcję!

Właśnie po to liczymy **współczynnik Cohen's kappa**:

$$\kappa = \frac{p_o - p_e}{1 - p_e}$$

gdzie `p_o` to zaobserwowana zgodność między człowiekiem a sędzią, a `p_e` to zgodność oczekiwana czystym przypadkiem przy danych rozkładach marginalnych obu oceniających. Dla naszego leniwego sędziego: człowiek daje `True` w 90% przypadków (`p_h = 0,9`), sędzia daje `True` w 100% przypadków (`p_j = 1,0`). Przypadkowa zgodność wynosi `p_e = 0,9 × 1,0 + 0,1 × 0,0 = 0,90`. Podstawiając do wzoru: `(0,90 - 0,90) / (1 - 0,90) = 0,0`! Cohen's kappa natychmiast demaskuje bezużytecznego sędziego z wynikiem `0,0`, podczas gdy na zbalansowanym zbiorze sędzia zgodny z człowiekiem w 9 na 10 przypadków osiąga `kappa = 0,80`. W praktyce produkcyjnej uznajemy sędziego LLM za dobrze skalibrowanego dopiero wtedy, gdy osiąga **`kappa >= 0,70`** (i jednocześnie monitorujemy osobno precyzję i czułość na klasie `FAIL`, żeby mieć pewność, że sędzia naprawdę wyłapuje błędy).

Ile kosztuje uruchomienie takiego sędziego w CI? Dla Golden Datasetu liczącego 100 przykładów, gdzie każdy przykład z kontekstem i rubryką ma ok. 1500 tokenów wejściowych i 150 tokenów wyjściowych sędziego, jeden pełny przebieg to 150 tys. tokenów wejściowych i 15 tys. wyjściowych. Przy stawce \$3 / \$15 za milion tokenów (klasa Sonnet) cały przebieg kosztuje około **\$0,68**, a przy szybszym modelu (klasa Flash/Mini) poniżej **\$0,08**. To ułamek ceny jednego incydentu na produkcji.

> **Pułapka:** Nie uruchamiaj pełnego zestawu 500 przypadków LLM-as-a-Judge na każdym pojedynczym pushu każdego commita. Podziel zestaw na szybki **Smoke Eval** (20–30 krytycznych przypadków uruchamianych na każdym Pull Requeście za kilka centów) oraz pełny **Nightly / Release Eval** (100–300 przypadków uruchamiany przed wydaniem na produkcję).

## 4. Eval Gate w CI/CD i regresja kosztu

Ostatnim elementem układanki jest podpięcie silnika metryk do automatyzacji CI/CD. Funkcja `ocen_bramke_ci` w naszym kodzie pilnuje jednocześnie trzech wymiarów: dopuszczalnego marginesu szumu na `pass_rate` (domyślnie `0,02`, bo wywołania LLM mają niewielką wariancję statystyczną), regresji wyszukiwania `Recall@5` (maksymalnie `0,03`) oraz **regresji kosztowej** (`max_wzrost_kosztu_mnoznik = 1,25`). Ten trzeci warunek chroni przed sytuacją, w której ktoś przypadkiem przełączył konfigurację na pięciokrotnie droższy model albo wyłączył *Prompt Caching* — jakość nawet nie spadła, ale rachunek na koniec miesiąca wzrósłby z \$2000 do \$10 000.

Spójrz na testy w [test_eval_gate.py](code/02-evals-i-ci-gate/test_eval_gate.py): sprawdzamy wszystkie trzy metryki oraz symulujemy dokładnie taki złośliwy Pull Request (`v2_bad`), w którym `pass_rate` spada z `0.92` na `0.85`, a średni koszt rośnie dwukrotnie — bramka musi go odrzucić i wypisać oba powody blokady.

```python
# plik: 02-evals-i-ci-gate/test_eval_gate.py
"""Testy metryk RAG (Recall@k, MRR), kalibracji Cohen's kappa oraz bramki CI/CD."""

from __future__ import annotations

import pytest

from eval_gate import (
    WynikPrzebieguEval,
    ocen_bramke_ci,
    policz_cohens_kappa,
    policz_mrr,
    policz_recall_at_k,
)


def test_recall_at_k_i_mrr_licza_poprawne_wartosci() -> None:
    assert policz_recall_at_k(["d1", "d2", "d3"], {"d2", "d4"}, k=3) == pytest.approx(0.5)
    assert policz_recall_at_k(["d1", "d2", "d3"], {"d2", "d4"}, k=1) == pytest.approx(0.0)

    # Zapytanie 1: trafienie na 1. pozycji (1.0), Zapytanie 2: na 2. pozycji (0.5) -> MRR = 0.75
    mrr = policz_mrr(
        [["d1", "d2"], ["d9", "d3", "d4"]],
        [{"d1"}, {"d3"}],
    )
    assert mrr == pytest.approx(0.75)


def test_cohens_kappa_demaskuje_leniwego_sedziego_mowiacego_zawsze_true() -> None:
    # 90% pozytywnych przykładów: leniwy sędzia mówiący zawsze True ma 90% accuracy, ale kappa=0!
    czlowiek = [True] * 9 + [False]
    leniwy_sedzia = [True] * 10
    assert policz_cohens_kappa(czlowiek, leniwy_sedzia) == pytest.approx(0.0)

    # Dobrze skalibrowany sędzia (zgodny w 9/10 na zbalansowanym zbiorze) -> kappa = 0.80
    czlowiek_bal = [True, True, True, True, True, False, False, False, False, False]
    dobry_sedzia = [True, True, True, True, False, False, False, False, False, False]
    assert policz_cohens_kappa(czlowiek_bal, dobry_sedzia) == pytest.approx(0.8)


def test_bramka_ci_blokuje_regresje_promptu_oraz_skok_kosztu() -> None:
    baseline = WynikPrzebieguEval(
        wersja_promptu="v1", pass_rate=0.92, recall_at_5=0.88, sredni_koszt_usd=0.010
    )

    dobry_pr = WynikPrzebieguEval(
        wersja_promptu="v2_ok", pass_rate=0.94, recall_at_5=0.87, sredni_koszt_usd=0.011
    )
    assert ocen_bramke_ci(baseline, dobry_pr).przepuszczono is True

    # Celowa regresja promptu (spadek pass_rate z 0.92 na 0.85) + 2x wyższy koszt!
    regresja_pr = WynikPrzebieguEval(
        wersja_promptu="v2_bad", pass_rate=0.85, recall_at_5=0.88, sredni_koszt_usd=0.020
    )
    decyzja = ocen_bramke_ci(baseline, regresja_pr)
    assert decyzja.przepuszczono is False
    assert len(decyzja.powody_blokady) == 2
    assert any("Regresja pass_rate" in p for p in decyzja.powody_blokady)
    assert any("Wzrost kosztu" in p for p in decyzja.powody_blokady)
```

W repozytorium produkcyjnym tę bramkę podpinasz bezpośrednio jako krok w **GitHub Actions** (np. `.github/workflows/eval-gate.yml`), wyzwalany przy zmianach w katalogach `prompts/`, `rag/` lub `models/`:

```yaml
name: LLM Eval Gate
on:
  pull_request:
    paths: ["prompts/**", "rag/**", "evals/**"]
jobs:
  eval-gate:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: astral-sh/setup-uv@v5
      - run: uv sync --frozen
      - run: uv run pytest -q evals/
        env:
          OPENAI_API_KEY: ${{ secrets.OPENAI_API_KEY }}
```

> **[TODO: LIVE-API]** (`API-10-01` w [TODO_LIVE_API.md](../TODO_LIVE_API.md)): W Fazie 1 zweryfikowaliśmy w 100% na żywo matematykę `Recall@k`, `MRR`, *Cohen's kappa* oraz logikę blokowania regresji w `ocen_bramke_ci` (wraz z testem mutacyjnym). W Fazie 2 uruchomimy pełnego sędziego LLM-as-a-Judge na realnych kluczach OpenAI, Anthropic i Gemini oraz zmierzymy faktyczną wartość `kappa` względem ręcznych etykiet na 30 przykładach.

## Ćwiczenia

1. **Test brzegowy `p_e == 1.0`:** Sprawdź, co zwraca `policz_cohens_kappa([True, True, True], [True, True, True])` oraz `policz_cohens_kappa([False, False], [True, True])`. Dlaczego w kodzie potrzebny jest osobny warunek `if p_e == 1.0:`?
2. **Projekt bramki CI dla latencji:** Rozszerz `WynikPrzebieguEval` o pole `p95_latencja_ms: float` i dodaj do `ocen_bramke_ci` warunek blokujący Pull Request, jeśli latencja p95 wzrośnie o więcej niż 30% względem baseline'u. Zaproponuj też, jaki test mutacyjny udowodni, że nowy warunek faktycznie działa.

<details><summary>Rozwiązania referencyjne</summary>

1. Gdy obie listy zawierają wyłącznie `True`, `p_h_true = 1.0` i `p_j_true = 1.0`, więc `p_e = 1.0`, a mianownik `1 - p_e` wyniósłby `0.0` (błąd `ZeroDivisionError`). Nasz warunek obsługuje to bezpiecznie i zwraca `1.0` dla pełnej zgodności (`[True, True, True]` vs `[True, True, True]`). W drugim przypadku (`[False, False]` vs `[True, True]`) `p_h_true = 0.0`, `p_j_true = 1.0`, więc `p_e = 0.0` i `p_o = 0.0`, co daje `kappa = 0.0`.
2. Dodajesz parametr `max_wzrost_latencji_mnoznik: float = 1.30` i sprawdzenie:
   ```python
   if kandydat.p95_latencja_ms > baseline.p95_latencja_ms * max_wzrost_latencji_mnoznik:
       powody.append(
           f"Regresja latencji p95: {kandydat.p95_latencja_ms:.1f} ms > "
           f"{baseline.p95_latencja_ms * max_wzrost_latencji_mnoznik:.1f} ms."
       )
   ```
   Test mutacyjny: zmień operator `>` na `<` albo zakomentuj blok `if` — dedykowany test z kandydatem mającym `p95_latencja_ms = 1400.0` przy baseline `1000.0` musi wtedy oblać (`przepuszczono` stanie się `True` zamiast `False`).

</details>

## Ściągawka

| Metryka / Warstwa | Co mierzy | Docelowy próg startowy | Koszt |
| :--- | :--- | :--- | :--- |
| Gradery deterministyczne | JSON/Pydantic, cytowania `[n]`, SQL AST, brak PII | 100% | \$0 |
| `Recall@5` | Czy właściwe dokumenty w ogóle trafiły do Top-5 | >= 0,85 | \$0 |
| `MRR` | Jak wysoko w rankingu stoi pierwszy trafny dokument | >= 0,70 | \$0 |
| *Cohen's kappa* (kalibracja) | Zgodność LLM-as-a-Judge z człowiekiem ponad przypadek | >= 0,70 | jednorazowy |
| Bramka CI (`Eval Gate`) | Regresja jakości, `Recall@5` i skoku kosztu na PR | blokada przy spadku > 2–3% | ~\$0,08–\$0,70 / PR |

## Podsumowanie

1. Zawsze zaczynaj od darmowych graderów deterministycznych i metryk wyszukiwania (`Recall@k`, `MRR`), a sędziego LLM-as-a-Judge rezerwuj wyłącznie dla właściwości semantycznych, takich jak wierność źródłom (*Faithfulness*).
2. Nigdy nie oceniaj jakości sędziego AI samą dokładnością (*accuracy*) na niezbalansowanym zbiorze — współczynnik **Cohen's kappa** natychmiast demaskuje sędziego powtarzającego klasę większościową.
3. Bramka **CI/CD Eval Gate** musi pilnować jednocześnie jakości (`pass_rate`, `Recall@5`) i ekonomii (`sredni_koszt_usd`), aby żaden Pull Request nie przepchnął po cichu regresji promptu ani wielokrotnego wzrostu rachunku za API.

---

**Poprzednia lekcja:** [1. Tracing OpenTelemetry, Langfuse i Error Analysis](01-tracing-opentelemetry-langfuse-i-error-analysis.md) · **Następna lekcja:** [3. Ewaluacja agentów: Trajectory Evaluation, `pass@k` vs `pass^k` i Multi-Turn User Simulator](03-ewaluacja-agentow-trajektorie-pass-k-i-user-simulator.md) · [Spis treści modułu](README.md) · [Spis treści serii](../README.md)
