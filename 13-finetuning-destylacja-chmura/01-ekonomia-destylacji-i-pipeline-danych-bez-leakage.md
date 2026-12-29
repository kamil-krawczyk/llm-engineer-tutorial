---
id: 11-01-ekonomia-destylacji-i-pipeline-danych-bez-leakage
title: Ekonomia destylacji i pipeline danych bez data leakage
difficulty: średniozaawansowany
section: Część VI — Fine-tuning, Serving GPU i Multimodalność / Voice
prerequisites:
  - 11-evals-i-obserwowalnosc/02-metryki-rag-cohens-kappa-i-ci-eval-gate.md
---

# 1. Ekonomia destylacji i pipeline danych bez data leakage

## Informacje o module

- **Poziom trudności:** średniozaawansowany.
- **Wymagania wstępne:** ukończony [Moduł 11: Obserwowalność i Evals](../11-evals-i-obserwowalnosc/README.md). Nie musisz znać PyTorcha ani głębokiego uczenia maszynowego — skupiamy się na inżynierii danych, ekonomii i poprawności statystycznej podziału zbiorów, bo to one w 80% decydują o sukcesie fine-tuningu.
- **Cele nauki:** po tej lekcji będziesz potrafić:
  1. Policzyć realny zwrot z inwestycji (ROI i liczbę dni do *break-even*) dla **destylacji modelu** z drogiego nauczyciela Frontier do małego, szybkiego ucznia.
  2. Zbudować deterministyczny potok filtracji i deduplikacji danych syntetycznych przed treningiem.
  3. Wykryć **wyciek danych** (*data leakage*) pomiędzy zbiorem treningowym (`train`) a testowym (`eval`/`test`) — również dla bliskich parafraz za pomocą podobieństwa 3-gramowego Jaccarda.

Początkujący zespoły AI wpadają w dwie przeciwstawne skrajności. Pierwsza grupa próbuje fine-tunować model pierwszego dnia projektu, żeby „wgrać mu wiedzę o regulaminie firmy” — to błąd architektoniczny, ponieważ fine-tuning uczy model **zachowania, formatu, stylu i specjalistycznego wnioskowania**, a nie aktualnej bazy faktów (do zmiennych faktów i cytowań służy RAG z Modułów 6–7). Druga grupa nigdy nie rozważa fine-tuningu i latami płaci \$20 000 miesięcznie za wywołania najdroższego modelu Frontier do powtarzalnego, wąskiego zadania klasyfikacji albo ekstrakcji JSON, które po zdestylowaniu mały model za \$1000 miesięcznie wykonałby szybciej i z niemal identyczną jakością.

W tej lekcji poznasz twardą matematykę decyzji o destylacji oraz zbudujesz najkrytyczniejszy element każdego projektu fine-tuningowego: **czysty, zweryfikowany potok danych bez duplikatów i bez wycieku danych do zbioru testowego**.

## 1. Kiedy fine-tuning ma sens, a kiedy przepala budżet

W praktyce produkcyjnej sięgasz po fine-tuning dopiero wtedy, gdy przeszedłeś już przez *Prompt Engineering*, *Structured Outputs* i *RAG*, masz gotowy *Golden Dataset* (Moduł 11) oraz twarde liczby z produkcji, a na stole leży co najmniej jeden z czterech problemów:
1. **Ekonomia w skali (destylacja):** twój model Frontier (np. klasa Opus / GPT-5 za \$5/\$25 za 1M tokenów) osiąga świetną jakość 96%, ale ruch wynosi 50 000 zapytań dziennie. Koszt jednego zapytania (1200 tok wejścia, 250 tok wyjścia) to `0,0012 × \$5 + 0,00025 × \$25 = \$0,01225`, czyli **\$18 375 miesięcznie**. Jeśli użyjesz tego nauczyciela do wygenerowania i zweryfikowania 1500 przykładów treningowych (koszt danych: ~\$18,38) i wytrenujesz na nich małego ucznia (koszt GPU ~\$40, inferencja \$0,30/\$1,20 za 1M tokenów), miesięczny rachunek spada do **\$990**! Oszczędzasz ponad **\$17 385 miesięcznie** (redukcja kosztu o **18,6×**), a jednorazowa inwestycja \$58,38 zwraca się w niecałe **3 godziny** działania produkcji!
2. **Latencja:** mały dostrojony model 8B lub Mini odpowiada 3–5× szybciej niż wielki model rozumujący, a ponadto pozwala skrócić 3000-tokenowy prompt z 15 przykładami *few-shot* do 100 tokenów, bo zasady zostały „wypalone” w wagach adaptera LoRA.
3. **Bardzo rygorystyczny styl lub język domenowy:** np. generowanie specyficznych raportów medycznych, notacji prawnych lub wewnętrznego DSL, gdzie nawet najlepsze prompty *few-shot* mylą się w 10% przypadków.
4. **Suwerenność danych (on-premise):** gdy chcesz uruchomić wyspecjalizowany model open-weight na własnym serwerze `vLLM` (Moduł 14) bez wysyłania danych na zewnątrz.

Kiedy **nie** robić fine-tuningu? Gdy twój ruch to 300 zapytań dziennie (oszczędność rzędu \$15 miesięcznie nigdy nie zwróci czasu inżyniera poświęconego na utrzymanie własnego modelu!), gdy specyfikacja zadania zmienia się co tydzień, albo gdy problemem jest brak aktualnych dokumentów (wtedy naprawiasz RAG, nie wagi modelu).

## 2. Kalkulator ROI destylacji i potok danych syntetycznych

W nowoczesnej **destylacji wiedzy** (ang. *Knowledge Distillation*) wykorzystujesz asymetrię: drogi model Frontier działa jako **nauczyciel** (*teacher*), który rozwiązuje zadania na historycznych danych wejściowych, a następnie każda wygenerowana odpowiedź przechodzi przez **twarde bramki filtracji** (walidator schematu JSON/Pydantic, testy jednostkowe, a dla zadań otwartych — sędzia LLM lub wyrywkowa recenzja eksperta). Do zbioru treningowego **ucznia** (*student*) trafiają wyłącznie przykłady, które przeszły wszystkie weryfikatory (*rejection sampling*).

```mermaid
flowchart LR
    Prod["Realne wejścia z produkcji"] --> Teacher["Nauczyciel (Frontier LLM)"]
    Teacher --> Filter["Filtracja deterministyczna (JSON / Reguły)"]
    Filter --> Dedup["Deduplikacja SHA-256"]
    Dedup --> Split["Podział Train / Val / Test"]
    Split --> Leak["Detektor Data Leakage (3-gram Jaccard)"]
    Leak --> Train["Trening SFT / LoRA Ucznia"]
```

## 3. Pipeline danych syntetycznych, deduplikacja i detekcja data leakage

Dwa błędy w przygotowaniu zbioru potrafią całkowicie zrujnować projekt fine-tuningowy: **zatrute duplikaty** oraz **wyciek danych** (*data leakage*). Jeśli w zbiorze 1000 przykładów ten sam szablon zgłoszenia powtarza się 150 razy z drobnymi różnicami wielkości liter lub spacji, model podczas treningu przeucza się (*overfitting*) na ten jeden wzorzec i traci zdolność generalizacji. Dlatego przed podziałem zbioru normalizujemy tekst (małe litery, zbicie białych znaków) i usuwamy duplikaty po skrócie SHA-256.

Jeszcze groźniejszy jest **wyciek danych** między `train` a `test` (Golden Dataset). Jeśli ten sam przykład (albo jego bliska parafraza z innym znakiem interpunkcyjnym na końcu) znajdzie się jednocześnie w zbiorze treningowym i w zbiorze ewaluacyjnym, twój wykres po treningu pokaże imponujące 99% skuteczności — ale model wcale nie nauczył się reguły, tylko **zapamiętał odpowiedź na pamięć**. Gdy trafi na produkcję, jakość spadnie do 60%. Zwykłe porównanie `if prompt in train_set` nie wystarcza, bo wystarczy usunąć znak zapytania na końcu zdania, żeby prosty hash nie zadziałał.

Rozwiązaniem z ręki w czystym Pythonie jest porównanie **3-gramów słów** (*word trigrams*) za pomocą indeksu **Jaccarda**:

$$J(A, B) = \frac{|A \cap B|}{|A \cup B|}$$

Dla dwóch identycznych zdań `J = 1,0`. Dla zdań różniących się jednym słowem lub znakiem interpunkcyjnym na końcu (jak w naszym teście: 8 wspólnych trigramów z 10 unikalnych), `J = 0,80` — przekracza próg `0,70` i natychmiast alarmuje inżyniera przed uruchomieniem płatnego treningu na GPU!

Spójrz na kompletną implementację w [distillation_pipeline.py](code/01-destylacja-i-dataset/distillation_pipeline.py) oraz testy w [test_distillation_pipeline.py](code/01-destylacja-i-dataset/test_distillation_pipeline.py).

```python
# plik: 01-destylacja-i-dataset/distillation_pipeline.py
"""Ekonomia destylacji (Frontier -> Student), deduplikacja i detekcja data leakage."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class RaportEkonomiiDestylacji:
    koszt_jednorazowy_usd: float
    koszt_miesieczny_nauczyciela_usd: float
    koszt_miesieczny_ucznia_usd: float
    oszczednosc_miesieczna_usd: float
    mnoznik_redukcji_kosztu: float
    dni_do_zwrotu: float


def policz_oplacalnosc_destylacji(
    *,
    zapytan_dziennie: int,
    sr_tokenow_in: int,
    sr_tokenow_out: int,
    cena_in_nauczyciel_1m: float,
    cena_out_nauczyciel_1m: float,
    cena_in_uczen_1m: float,
    cena_out_uczen_1m: float,
    liczba_przykladow_treningowych: int = 1000,
    koszt_treningu_gpu_usd: float = 25.0,
) -> RaportEkonomiiDestylacji:
    """Porównuje miesięczny koszt inferencji Frontier vs zdystylowanego ucznia i liczy ROI."""
    if zapytan_dziennie <= 0:
        raise ValueError("Liczba zapytań dziennie musi być dodatnia.")

    koszt_1_nauczyciel = (
        (sr_tokenow_in / 1_000_000) * cena_in_nauczyciel_1m
        + (sr_tokenow_out / 1_000_000) * cena_out_nauczyciel_1m
    )
    koszt_1_uczen = (
        (sr_tokenow_in / 1_000_000) * cena_in_uczen_1m
        + (sr_tokenow_out / 1_000_000) * cena_out_uczen_1m
    )

    koszt_generacji_danych = liczba_przykladow_treningowych * koszt_1_nauczyciel
    koszt_jednorazowy = round(koszt_generacji_danych + koszt_treningu_gpu_usd, 2)

    mies_nauczyciel = round(zapytan_dziennie * 30 * koszt_1_nauczyciel, 2)
    mies_uczen = round(zapytan_dziennie * 30 * koszt_1_uczen, 2)
    oszczednosc = round(mies_nauczyciel - mies_uczen, 2)
    mnoznik = round(mies_nauczyciel / mies_uczen, 2) if mies_uczen > 0 else 0.0

    dzienna_oszczednosc = (mies_nauczyciel - mies_uczen) / 30.0
    dni_zwrotu = (
        round(koszt_jednorazowy / dzienna_oszczednosc, 1)
        if dzienna_oszczednosc > 0
        else float("inf")
    )

    return RaportEkonomiiDestylacji(
        koszt_jednorazowy_usd=koszt_jednorazowy,
        koszt_miesieczny_nauczyciela_usd=mies_nauczyciel,
        koszt_miesieczny_ucznia_usd=mies_uczen,
        oszczednosc_miesieczna_usd=oszczednosc,
        mnoznik_redukcji_kosztu=mnoznik,
        dni_do_zwrotu=dni_zwrotu,
    )


@dataclass(frozen=True, slots=True)
class PrzykladSyntetyczny:
    prompt: str
    odpowiedz_json: str


_WHITESPACE_RE = re.compile(r"\s+")


def normalizuj_tekst(tekst: str) -> str:
    return _WHITESPACE_RE.sub(" ", tekst.strip().lower())


def filtruj_i_deduplikuj(
    przyklady: list[PrzykladSyntetyczny],
    *,
    wymagane_klucze_json: frozenset[str],
) -> list[PrzykladSyntetyczny]:
    """Odrzuca przykłady z błędnym JSON/brakiem kluczy oraz duplikaty po znormalizowanym hashu."""
    wynik: list[PrzykladSyntetyczny] = []
    widziane_hashe: set[str] = set()

    for p in przyklady:
        try:
            dane = json.loads(p.odpowiedz_json)
        except json.JSONDecodeError:
            continue
        if not isinstance(dane, dict) or not wymagane_klucze_json.issubset(dane.keys()):
            continue

        skrot = hashlib.sha256(normalizuj_tekst(p.prompt).encode("utf-8")).hexdigest()
        if skrot in widziane_hashe:
            continue
        widziane_hashe.add(skrot)
        wynik.append(p)
    return wynik


def _trigramy_slow(tekst: str) -> set[tuple[str, ...]]:
    slowa = normalizuj_tekst(tekst).split()
    if len(slowa) < 3:
        return {tuple(slowa)}
    return {tuple(slowa[i : i + 3]) for i in range(len(slowa) - 2)}


def wykryj_data_leakage(
    train_prompty: list[str],
    eval_prompty: list[str],
    *,
    prog_jaccard: float = 0.65,
) -> list[tuple[int, int, float]]:
    """Wykrywa wyciek danych (exact match i bliskie parafrazy 3-gramowe) między train a eval."""
    wycieki: list[tuple[int, int, float]] = []
    zbiory_train = [_trigramy_slow(t) for t in train_prompty]

    for idx_eval, tekst_eval in enumerate(eval_prompty):
        zbior_eval = _trigramy_slow(tekst_eval)
        for idx_train, zbior_train in enumerate(zbiory_train):
            suma = len(zbior_eval | zbior_train)
            podobienstwo = len(zbior_eval & zbior_train) / suma if suma > 0 else 0.0
            if podobienstwo >= prog_jaccard:
                wycieki.append((idx_train, idx_eval, round(podobienstwo, 3)))
    return wycieki
```

```python
# plik: 01-destylacja-i-dataset/test_distillation_pipeline.py
"""Testy kalkulatora destylacji, deduplikacji syntetycznej i detektora data leakage."""

from __future__ import annotations

import pytest

from distillation_pipeline import (
    PrzykladSyntetyczny,
    filtruj_i_deduplikuj,
    policz_oplacalnosc_destylacji,
    wykryj_data_leakage,
)


def test_ekonomia_destylacji_pokazuje_ponad_10x_redukcje_i_szybki_zwrot() -> None:
    raport = policz_oplacalnosc_destylacji(
        zapytan_dziennie=50_000,
        sr_tokenow_in=1_200,
        sr_tokenow_out=250,
        cena_in_nauczyciel_1m=5.0,
        cena_out_nauczyciel_1m=25.0,
        cena_in_uczen_1m=0.30,
        cena_out_uczen_1m=1.20,
        liczba_przykladow_treningowych=1_500,
        koszt_treningu_gpu_usd=40.0,
    )
    assert raport.mnoznik_redukcji_kosztu > 15.0
    assert raport.oszczednosc_miesieczna_usd > 15_000.0
    assert raport.dni_do_zwrotu < 1.0


def test_filtracja_i_deduplikacja_odrzuca_zly_json_i_duplikaty_z_innym_case() -> None:
    surowe = [
        PrzykladSyntetyczny("Klasyfikuj fakturę A", '{"kategoria": "IT", "pilne": false}'),
        PrzykladSyntetyczny("  klasyfikuj   fakturę a ", '{"kategoria": "IT", "pilne": false}'),
        PrzykladSyntetyczny("Klasyfikuj fakturę B", "niepoprawny json {"),
        PrzykladSyntetyczny("Klasyfikuj fakturę C", '{"kategoria": "HR"}'),  # brak klucza 'pilne'
    ]
    czyste = filtruj_i_deduplikuj(
        surowe,
        wymagane_klucze_json=frozenset({"kategoria", "pilne"}),
    )
    assert len(czyste) == 1
    assert czyste[0].prompt == "Klasyfikuj fakturę A"


def test_wykrywanie_data_leakage_lapie_duplikaty_i_bliskie_parafrazy() -> None:
    train = [
        "Jak złożyć wniosek o zwrot kosztów delegacji zagranicznej w systemie ERP?",
        "Jaki jest limit urlopu na żądanie w polskim kodeksie pracy?",
    ]
    test_set = [
        "Jak złożyć wniosek o zwrot kosztów delegacji zagranicznej w systemie ERP",  # prawie 1:1
        "Ile dni trwa okres wypowiedzenia umowy B2B w naszej firmie?",
    ]
    wycieki = wykryj_data_leakage(train, test_set, prog_jaccard=0.70)
    assert len(wycieki) == 1
    idx_train, idx_eval, score = wycieki[0]
    assert (idx_train, idx_eval) == (0, 0)
    assert score == pytest.approx(0.8)
```

> **W produkcji:** W dużych zbiorach (np. 100 000 przykładów) porównanie każdy-z-każdym w `wykryj_data_leakage` ma złożoność `O(N × M)`. W takiej skali zastępujesz pętlę zagnieżdżoną strukturą **MinHash LSH** (np. biblioteka `datasketch`) albo porównujesz najbliższych sąsiadów wektorowych w Qdrant, co redukuje czas z godzin do kilku sekund przy zachowaniu tej samej zasady ochrony zbioru testowego.

## Ćwiczenia

1. **Analiza progu opłacalności:** Użyj `policz_oplacalnosc_destylacji` dla małego produktu obsługującego 500 zapytań dziennie (te same stawki co w teście, ale dodaj realny koszt pracy inżyniera w wysokości \$1500 jako `koszt_treningu_gpu_usd=1540.0`). Po ilu dniach inwestycja się zwróci i czy w takiej skali warto robić fine-tuning?
2. **Usuwanie interpunkcji przed trigramami:** W teście `wykryj_data_leakage` zdanie ze znakiem zapytania na końcu miało podobieństwo `0.8` zamiast `1.0`. Zmodyfikuj `normalizuj_tekst`, aby usuwało znaki interpunkcyjne (`[.,?!;:]`), i sprawdź, jak zmieni się wynik.

<details><summary>Rozwiązania referencyjne</summary>

1. Przy 500 zapytaniach dziennie nauczyciel kosztuje ~\$183,75/miesiąc, a uczeń ~\$9,90/miesiąc (oszczędność \$173,85/miesiąc, czyli ~\$5,80 dziennie). Przy koszcie wejścia \$1540 zwrot zajmie około **265 dni** (~9 miesięcy) — w tej skali w ekosystemie LLM, gdzie ceny modeli spadają co pół roku, fine-tuning nie ma sensu ekonomicznego; lepiej zostać przy Prompt Cachingu i Batch API.
2. Dodanie `re.sub(r"[^\w\s]", "", tekst)` w `normalizuj_tekst` spowoduje, że oba zdania wygenerują identyczne 3-gramy i wynik wzrośnie z `0.8` do `1.0`.

</details>

## Ściągawka

| Sytuacja | Wybierz RAG / Prompt | Wybierz Destylację / Fine-tuning |
| :--- | :--- | :--- |
| Zmienne fakty firmowe i cytowania | Tak | Nie |
| Ruch < 1000 zapytań dziennie | Tak | Nie (za długi zwrot ROI) |
| Ruch 50k+ zapytań/dzień na powtarzalnym zadaniu | Za drogie na Frontier | Tak (10–20× taniej, zwrot w dni) |
| Wymagana niska latencja i krótki prompt | Ograniczone | Tak (wypalenie instrukcji w wagach) |

## Podsumowanie

1. Destylacja z drogiego modelu Frontier do małego ucznia zwraca się w ciągu godzin lub dni przy dużym wolumenie powtarzalnych zapytań, redukując rachunek za API nawet o 15–20×.
2. Jakość zbioru treningowego zawsze wygrywa z jego rozmiarem: 1000 zdeduplikowanych przykładów zweryfikowanych twardymi regułami bije 20 000 zaszumionych logów.
3. Przed każdym treningiem uruchamiaj automatyczny detektor *data leakage* między `train` a `eval`/`test` (nie tylko exact-match, lecz także 3-gram Jaccard), aby nie oszukiwać samego siebie sztucznie zawyżoną ewaluacją.

---

**Poprzednia lekcja:** [Moduł 12, Lekcja 2: PII Redaction & Vault oraz ZDR, RODO i EU AI Act w B2B](../12-bezpieczenstwo-i-guardrails/02-pii-vault-i-zgodnosc-b2b-zdr-rodo.md) · **Następna lekcja:** [2. SFT / LoRA, DPO / GRPO oraz zadania w OpenAI Fine-Tuning API i Modal](02-sft-lora-dpo-openai-i-modal.md) · [Spis treści modułu](README.md) · [Spis treści serii](../README.md)
