---
id: 11-02-sft-lora-dpo-openai-i-modal
title: SFT / LoRA, DPO / GRPO oraz zadania w OpenAI Fine-Tuning API i Modal
difficulty: zaawansowany
section: Część VI — Fine-tuning, Serving GPU i Multimodalność / Voice
prerequisites:
  - 13-finetuning-destylacja-chmura/01-ekonomia-destylacji-i-pipeline-danych-bez-leakage.md
---

# 2. SFT / LoRA, DPO / GRPO oraz zadania w OpenAI Fine-Tuning API i Modal

## Informacje o module

- **Poziom trudności:** zaawansowany.
- **Wymagania wstępne:** [Lekcja 1: Ekonomia destylacji i pipeline danych bez data leakage](01-ekonomia-destylacji-i-pipeline-danych-bez-leakage.md). Nie potrzebujesz własnej karty NVIDIA — w Fazie 1 zweryfikujesz lokalnie walidatory plików JSONL i skrypty wdrożeniowe, a rzeczywiste uruchomienie na OpenAI / Modal GPU odkładamy do Fazy 2 (`[TODO: LIVE-API]`).
- **Cele nauki:** po tej lekcji będziesz potrafić:
  1. Wyjaśnić różnicę mechaniczną między **SFT**, **LoRA / QLoRA**, **DPO** oraz **GRPO / RFT** (*Reinforcement Fine-Tuning*) i dobrać właściwą metodę do problemu.
  2. Zwalidować pliki JSONL pod **OpenAI Fine-Tuning API** (SFT) oraz pod trening preferencji **DPO** przed wysłaniem ich na płatny klaster GPU.
  3. Przygotować powtarzalny skrypt treningowy LoRA na wynajętym serwerless GPU (**Modal / RunPod**) oraz przeprowadzić uczciwą ewaluację przed vs po na Golden Dataset z Modułu 11.

Kiedy masz już czysty, zdeduplikowany zbiór danych bez *data leakage*, stajesz przed wyborem konkretnej techniki strojenia modelu oraz platformy wykonawczej. W dzisiejszej inżynierii LLM nie trenuje się już niemal nigdy wszystkich miliardów wag modelu od zera (*full fine-tuning*), bo wymagałoby to klastra ośmiu kart H100 i dziesiątek tysięcy dolarów. Zamiast tego korzystasz z **adapterów niskiego rzędu (LoRA)**, zarządzanych API (takich jak **OpenAI Fine-Tuning API**) albo nowoczesnych metod strojenia preferencji i wnioskowania (**DPO** i **GRPO / RFT**).

## 1. Jak działa SFT, LoRA, DPO oraz GRPO / RFT pod spodem

**SFT (Supervised Fine-Tuning)** to najprostszy etap: pokazujesz modelowi pary `(wejście, wzorcowa odpowiedź asystenta)` i minimalizujesz entropię krzyżową (*cross-entropy loss*) na tokenach odpowiedzi asystenta. SFT świetnie uczy formatu JSON, tonu komunikacji i wzorców wywoływania narzędzi. Ponieważ jednak zamraża się gigantyczną macierz wag bazowych $W_0$ (np. $4096 \times 4096$), w metodzie **LoRA (Low-Rank Adaptation)** doklejasz obok niej dwie malutkie, trenowalne macierze $A$ i $B$ o małym rzędzie $r$ (np. `r = 16` lub `32`):

$$W' = W_0 + \frac{\alpha}{r} B A$$

Zamiast aktualizować 16,7 miliona parametrów w jednej warstwie, trenujesz zaledwie `2 × 4096 × 16 = 131 072` parametrów — ponad **120× mniej pamięci** na stany optymalizatora AdamW! W wariancie **QLoRA** bazowe wagi $W_0$ trzymasz w 4-bitowej precyzji NF4, dzięki czemu model 8B–14B wytrenujesz na pojedynczej karcie GPU 24 GB (L4 / A10G za ok. \$0,80–\$1,10 za godzinę).

Kiedy samo SFT nie wystarcza? SFT uczy model, *co ma mówić*, ale nie karze go wystarczająco mocno za subtelne błędy, które brzmią bardzo podobnie do poprawnej odpowiedzi (np. halucynacja cytowania albo zbyt wylewny styl). Tu wchodzi **DPO (Direct Preference Optimization)**. Zamiast pojedynczej odpowiedzi dajesz modelowi trójki `(prompt, chosen, rejected)` — czyli obok dobrej odpowiedzi pokazujesz mu konkretną złą odpowiedź, której **ma unikać**. Pod spodem DPO zwiększa prawdopodobieństwo wygenerowania `chosen` i jednocześnie obniża prawdopodobieństwo `rejected` względem modelu referencyjnego, bez potrzeby trenowania osobnej sieci nagrody (*reward model* z klasycznego RLHF).

Najnowszym kierunkiem w produkcji (spopularyzowanym przez modele rozumujące i **OpenAI Reinforcement Fine-Tuning — RFT**) jest **GRPO (Group Relative Policy Optimization)**. W GRPO nie musisz ręcznie pisać par `chosen`/`rejected` dla każdego przykładu! Zamiast tego dostarczasz **deterministyczny weryfikator (grader)** — na przykład testy jednostkowe dla generowanego kodu, walidator `sqlglot` + wynik zapytania SQL albo poprawność wyniku matematycznego. Model generuje grupę $G$ (np. 8) różnych odpowiedzi na to samo pytanie, grader wystawia każdej ocenę, a algorytm wzmacnia ścieżki rozumowania, które osiągnęły wynik lepszy od średniej w grupie.

## 2. Walidacja formatów SFT i DPO przed wysyłką na GPU

Jednym z najbardziej irytujących błędów w praktyce jest wysłanie 50 MB pliku JSONL na OpenAI Fine-Tuning API albo na wynajęte GPU w Modal i odkrycie po 20 minutach ładowania wag, że wiersz nr 843 ma uciętą klamrę, pustą odpowiedź albo ostatnią wiadomość z rolą `user` zamiast `assistant` (a w DPO identyczne pole `chosen` i `rejected`, co daje zerowy gradient i marnuje czas GPU).

Dlatego w naszym projekcie [training_formats.py](code/02-sft-dpo-walidator/training_formats.py) budujemy ścisły walidator w `Pydantic v2`, który uruchamiasz w 0,1 sekundy lokalnie jako bramkę przed każdym zadaniem treningowym.

```python
# plik: 02-sft-dpo-walidator/training_formats.py
"""Walidator plików JSONL dla OpenAI SFT Fine-Tuning API oraz par preferencji DPO."""

from __future__ import annotations

import json
from typing import Literal

from pydantic import BaseModel, Field, model_validator


class WiadomoscSFT(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str = Field(min_length=1)


class WierszSFT(BaseModel):
    """Pojedynczy rekord rozmowy wymagany przez OpenAI Fine-Tuning API i TRL SFTTrainer."""

    messages: list[WiadomoscSFT] = Field(min_length=2)

    @model_validator(mode="after")
    def sprawdz_strukture_rozmowy(self) -> WierszSFT:
        if self.messages[-1].role != "assistant":
            raise ValueError("Ostatnia wiadomość w przykładzie SFT musi mieć rolę 'assistant'.")
        if not any(m.role == "user" for m in self.messages):
            raise ValueError("Przykład SFT musi zawierać co najmniej jedną wiadomość 'user'.")
        return self


class ParaDPO(BaseModel):
    """Pojedyncza para preferencji (prompt, chosen, rejected) do treningu DPO."""

    prompt: str = Field(min_length=5)
    chosen: str = Field(min_length=1)
    rejected: str = Field(min_length=1)

    @model_validator(mode="after")
    def sprawdz_roznice_par(self) -> ParaDPO:
        if self.chosen.strip() == self.rejected.strip():
            raise ValueError("Odpowiedzi 'chosen' i 'rejected' w parze DPO muszą się różnić.")
        return self


def zwaliduj_jsonl_sft(linie_jsonl: list[str]) -> tuple[list[WierszSFT], list[str]]:
    """Waliduje wszystkie linie zbioru SFT przed wysłaniem pliku na serwer treningowy."""
    poprawne: list[WierszSFT] = []
    bledy: list[str] = []
    for nr, linia in enumerate(linie_jsonl, start=1):
        if not linia.strip():
            continue
        try:
            poprawne.append(WierszSFT.model_validate_json(linia))
        except Exception as exc:
            bledy.append(f"Linia {nr}: {exc}")
    return poprawne, bledy


def zwaliduj_jsonl_dpo(linie_jsonl: list[str]) -> tuple[list[ParaDPO], list[str]]:
    """Waliduje pary preferencji DPO pod trening TRL / Modal / RunPod."""
    poprawne: list[ParaDPO] = []
    bledy: list[str] = []
    for nr, linia in enumerate(linie_jsonl, start=1):
        if not linia.strip():
            continue
        try:
            dane = json.loads(linia)
            poprawne.append(ParaDPO.model_validate(dane))
        except Exception as exc:
            bledy.append(f"Linia {nr}: {exc}")
    return poprawne, bledy
```

Testy w [test_training_formats.py](code/02-sft-dpo-walidator/test_training_formats.py) pilnują obu kontraktów, a test mutacyjny potwierdził, że wyłączenie warunku `chosen != rejected` natychmiast oblewa pakiet testowy.

```python
# plik: 02-sft-dpo-walidator/test_training_formats.py
"""Testy walidatora formatów SFT JSONL (OpenAI API) i par preferencji DPO."""

from __future__ import annotations

import json

from training_formats import zwaliduj_jsonl_dpo, zwaliduj_jsonl_sft


def test_walidator_sft_akceptuje_poprawny_rekord_i_odrzuca_brak_asystenta() -> None:
    dobry = json.dumps(
        {
            "messages": [
                {"role": "system", "content": "Klasyfikuj zgłoszenia."},
                {"role": "user", "content": "Nie działa płatność kartą."},
                {"role": "assistant", "content": '{"kategoria": "platnosci"}'},
            ]
        }
    )
    zly_koniec = json.dumps(
        {
            "messages": [
                {"role": "system", "content": "Klasyfikuj zgłoszenia."},
                {"role": "user", "content": "Brak odpowiedzi asystenta."},
            ]
        }
    )

    poprawne, bledy = zwaliduj_jsonl_sft([dobry, zly_koniec])
    assert len(poprawne) == 1
    assert len(bledy) == 1
    assert "assistant" in bledy[0]


def test_walidator_dpo_blokuje_identyczne_chosen_i_rejected() -> None:
    dobra_para = json.dumps(
        {
            "prompt": "Podaj termin zwrotu towaru.",
            "chosen": "Masz 14 dni kalendarzowych na zwrot zgodnie z regulaminem [1].",
            "rejected": "Chyba 30 dni, ale nie jestem pewien.",
        }
    )
    zla_para = json.dumps(
        {
            "prompt": "Podaj termin zwrotu towaru.",
            "chosen": "Masz 14 dni.",
            "rejected": "  Masz 14 dni. ",
        }
    )

    poprawne, bledy = zwaliduj_jsonl_dpo([dobra_para, zla_para])
    assert len(poprawne) == 1
    assert len(bledy) == 1
    assert "muszą się różnić" in bledy[0]
```

## 3. Uruchamianie treningu: OpenAI Fine-Tuning API oraz Modal GPU (LoRA)

Gdy plik JSONL przejdzie walidację i test *data leakage*, masz dwie główne ścieżki uruchomienia:
- **Ścieżka zarządzana (OpenAI Fine-Tuning API):** wgrywasz zwalidowany plik `train.jsonl` i `val.jsonl` przez `client.files.create(file=..., purpose="fine-tune")`, a następnie uruchamiasz `client.fine_tuning.jobs.create(training_file=..., validation_file=..., model="gpt-4.1-mini")`. Koszt dla 1000 przykładów (~600 tys. tokenów × 3 epoki = 1,8M tokenów) to zaledwie kilka dolarów, bez zarządzania żadnym serwerem GPU.
- **Ścieżka open-weight na wynajętym serverless GPU (Modal / RunPod):** gdy chcesz pełnej własności wag (np. Qwen / Llama pod `vLLM` z Modułu 14), definiujesz funkcję w **Modal** z dekoratorem `@app.function(gpu="A10G", timeout=3600)` wykorzystującą bibliotekę `trl` (`SFTTrainer` / `DPOTrainer`) oraz `peft` (`LoraConfig(r=16, lora_alpha=32, target_modules="all-linear")`). Płacisz wyłącznie za sekundy faktycznego treningu (dla 1000 przykładów na A10G to ok. 10–15 minut, czyli ~\$0,30–\$0,50!).

> **[TODO: LIVE-API]** (`API-12-01` w [TODO_LIVE_API.md](../TODO_LIVE_API.md)): W Fazie 1 zweryfikowaliśmy lokalnie cały potok przygotowania, deduplikacji, detekcji *data leakage* oraz walidacji SFT/DPO JSONL. W Fazie 2 po dostarczeniu `OPENAI_API_KEY` lub `MODAL_TOKEN_ID` uruchomimy 1 krótki trening SFT/LoRA i porównamy metryki przed vs po na Golden Dataset.

## 4. Ewaluacja przed vs po na Golden Dataset

Nigdy nie wdrażaj dostrojonego modelu tylko dlatego, że krzywa *training loss* ładnie spadła! Spadający *loss* na zbiorze treningowym oznacza czasem **katastrofalne zapominanie** (*catastrophic forgetting*), w którym model świetnie generuje twój nowy JSON, ale przestał poprawnie obsługiwać odmowy albo polską gramatykę. Dlatego po każdym treningu uruchamiasz **ten sam Golden Dataset oraz tę samą bramkę CI z Modułu 11** dla trzech kandydatów jednocześnie:
1. Model bazowy (np. `gpt-4.1-mini` bez fine-tuningu) — punkt odniesienia.
2. Nauczyciel Frontier (np. `claude-sonnet-4-6` / `gpt-4.1`) — sufit jakości i kosztu.
3. Twój dostrojony uczeń (`ft:gpt-4.1-mini:...` lub adapter LoRA na `vLLM`) — kandydat do wdrożenia.

Kandydat wygrywa tylko wtedy, gdy bije model bazowy wyraźnym marginesem na metrykach domenowych, utrzymuje co najmniej 95% jakości nauczyciela Frontier (zero regresji na testach bezpieczeństwa z Modułu 12!) i dowozi założoną redukcję kosztu lub latencji.

## Ćwiczenia

1. **Limit tokenów w walidatorze SFT:** Dodaj do `WierszSFT` walidator sprawdzający, czy szacowana liczba tokenów całej rozmowy (`sum(len(m.content) // 4 for m in self.messages)`) nie przekracza 8192 tokenów, aby zapobiec cichemu ucinaniu przykładów podczas treningu.
2. **Wybór metody (SFT vs DPO vs GRPO):** Twój zespół buduje model generujący zapytania SQL (`Text-to-SQL` z Modułu 7) i ma bazę 2000 pytań wraz z testową bazą SQLite pozwalającą automatycznie sprawdzić, czy wynik zapytania zgadza się z oczekiwaną tabelą. Którą metodę (SFT, DPO czy GRPO/RFT) wybierzesz i dlaczego?

<details><summary>Rozwiązania referencyjne</summary>

1. W `sprawdz_strukture_rozmowy` dopisz:
   ```python
   szacowane_tokeny = sum(len(m.content) // 4 for m in self.messages)
   if szacowane_tokeny > 8192:
       raise ValueError(f"Przykład przekracza limit 8192 tokenów (~{szacowane_tokeny}).")
   ```
2. Najlepszym wyborem jest **SFT (rozgrzewka formatu) → GRPO / RFT**. Ponieważ masz w 100% deterministyczny, automatyczny weryfikator (uruchomienie wygenerowanego SQL na bazie testowej + porównanie wyników i walidacja `sqlglot`), GRPO potrafi nagradzać dowolne poprawne zapytanie SQL (nawet jeśli różni się składniowo od jednego wzorca), bez ręcznego tworzenia par `chosen`/`rejected`.

</details>

## Ściągawka

| Metoda | Format danych | Kiedy używać |
| :--- | :--- | :--- |
| **SFT / LoRA** | `messages` (system/user/assistant) | Nauka formatu, stylu, destylacja z nauczyciela Frontier |
| **DPO** | `(prompt, chosen, rejected)` | Oduczanie konkretnych złych nawyków i strojenie preferencji |
| **GRPO / RFT** | `prompt` + automatyczny grader | Zadania z weryfikowalnym wynikiem (kod, SQL, matematyka, JSON) |

## Podsumowanie

1. **LoRA / QLoRA** pozwala dostrajać modele miliardowe przy ułamku pamięci VRAM (rzędu pojedynczej karty A10G/L4), aktualizując jedynie niskorzędowe macierze adapterów.
2. Ścisła walidacja JSONL w `Pydantic v2` przed wysłaniem zadania do OpenAI API lub Modal chroni przed stratą czasu i budżetu GPU na uszkodzonych rekordach.
3. Sukces fine-tuningu potwierdza wyłącznie porównanie *bazowy vs nauczyciel vs dostrojony* na tym samym, wolnym od *data leakage* Golden Dataset z Modułu 11.

---

**Poprzednia lekcja:** [1. Ekonomia destylacji i pipeline danych bez data leakage](01-ekonomia-destylacji-i-pipeline-danych-bez-leakage.md) · **Następny moduł:** [Moduł 14: Produkcyjny Serving Open-Weight (`vLLM` / `SGLang`) i FinOps](../14-serving-vllm-i-finops/README.md) · [Spis treści modułu](README.md) · [Spis treści serii](../README.md)
