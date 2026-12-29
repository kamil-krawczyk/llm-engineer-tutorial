---
id: llm-eng-05-02
title: Modele rozumujące (Reasoning Models) i 100% niezawodne Structured Outputs
difficulty: Średni
section: Część II — Rdzeń LLM Engineeringu: API Frontier, Kontekst i Dane Strukturalne
prerequisites:
  - 01-context-engineering-i-wersjonowanie-promptow.md
---

# 2. Modele rozumujące (*Reasoning Models*) i 100% niezawodne Structured Outputs

## Informacje o module

- **Poziom trudności:** Średni.
- **Wymagania wstępne:** [Lekcja 1: Context Engineering](01-context-engineering-i-wersjonowanie-promptow.md) oraz [Pydantic v2](../01-python-podstawy-i-pydantic/03-pydantic-v2-i-pytest.md). Nie musisz znać teorii automatów skończonych — wyjaśniamy mechanizm *constrained decoding* od intuicji.
- **Cele nauki:** Po tej lekcji potrafisz:
  1. Wyjaśnić, jak działają modele rozumujące (*Reasoning Models*) u OpenAI, Anthropic i Google, jak rozliczane są ukryte tokeny myślenia oraz policzyć dokładnie, kiedy ich włączenie przepala budżet i latencję.
  2. Wyjaśnić pod spodem mechanizm **dekodowania z ograniczeniem gramatycznym** (*constrained decoding*) stojący za *Structured Outputs* i zaprojektować schemat `Pydantic v2` zwiększający trafność modelu (zasada pola `uzasadnienie` przed polem `decyzja`).
  3. Zaimplementować produkcyjną ekstrakcję strukturalną na prawdziwym `openai` SDK z jawną obsługą dwóch krytycznych przypadków brzegowych: odmowy polityki bezpieczeństwa (`refusal`) oraz ucięcia JSON-a przez `max_tokens` (`finish_reason == "length"`).

---

W integracji LLM z prawdziwymi systemami backendowymi (bazy danych, kolejki zdarzeń, automatyczny routing zgłoszeń, wystawianie faktur) luźny akapit tekstu jest bezużyteczny — potrzebujesz deterministycznego obiektu JSON pasującego co do pola do Twojego modelu `Pydantic v2`. Do niedawna programiści dopisywali na końcu promptu błagania w stylu *„BŁAGAM ZWRÓĆ TYLKO POPRAWNY JSON BEZ ŻADNEGO KOMENTARZA”* i pisali pętle naprawcze dla 5% wywołań, w których model dodał przecinek albo zmienił nazwę pola.

Dziś problem poprawności składniowej został rozwiązany u samych podstaw generacji tokenów przez **Structured Outputs**, a równolegle pojawiła się nowa klasa modeli — **modele rozumujące** (*Reasoning Models*) — które zanim wyplują wynikowy JSON, potrafią poświęcić kilka tysięcy tokenów wewnętrznego myślenia na analizę trudnej sprawy. W tej lekcji pokażemy, jak działają oba mechanizmy pod spodem, jak mądrze sterować ich kosztem oraz jakie dwie pułapki (`refusal` i `finish_reason == "length"`) nadal potrafią wyłożyć produkcję nawet przy włączonym `strict: True`.

## 1. Modele rozumujące: jak działają tokeny myślenia i kiedy przepalają budżet

Klasyczny model językowy przeznacza stałą ilość obliczeń (*FLOPs*) na każdy wygenerowany token odpowiedzi. Jeśli zadasz mu proste pytanie (*„Jaka jest stolica Polski?”*) oraz złożoną łamigłówkę prawniczą (*„Czy umowa nr 4 z aneksem z 2025 r. wyklucza kary umowne przy opóźnieniu podwykonawcy?”*), model bez trybu rozumowania musi podjąć decyzję „od razu w jednym przelocie” po przeczytaniu promptu.

**Modele rozumujące** (rodzina OpenAI `o3`/`o4-mini`/`gpt-5` z `reasoning_effort`, Anthropic Claude z *Extended Thinking* `thinking: {"type": "enabled", "budget_tokens": ...}`, Google Gemini z `thinking_config: {"thinking_budget": ...}`) oddzielają fazę myślenia od fazy odpowiedzi. Przed napisaniem pierwszego znaku widocznego wyniku model generuje wewnętrzny łańcuch tokenów rozumowania (*thinking / reasoning tokens*), w którym weryfikuje hipotezy, sprawdza przypadki brzegowe i wycofuje się ze ślepych zaułków.

Kluczowy fakt ekonomiczny, na którym wykładają się zespoły w pierwszych tygodniach: **tokeny myślenia są płatne jak drogie tokeny wyjściowe (*output tokens*) i wliczają się w całkowitą latencję!** Policzmy tę różnicę dla prostego klasyfikatora zgłoszeń (20 000 zgłoszeń dziennie, stawka \$3 / \$15 za 1M tokenów, 1 000 tokenów wejścia, 80 tokenów wyjściowego JSON-a):
- **Bez trybu rozumowania (`thinking=disabled`):** koszt 1 zapytania to $\frac{1000}{10^6}\times 3 + \frac{80}{10^6}\times 15 = 0{,}0042\text{ USD}$, czas odpowiedzi ~0,6 s → **\$2 520 / miesiąc**.
- **Z włączonym rozumowaniem (`high`, średnio 3 000 ukrytych tokenów myślenia):** płacisz dodatkowo za 3 000 tokenów wyjściowych: $\frac{3000}{10^6}\times 15 = 0{,}045\text{ USD}$ na jedno zapytanie! Łączny koszt rośnie do **\$0,0492** na zapytanie (prawie **12× drożej**!), czas odpowiedzi rośnie z 0,6 s do **15–25 sekund**, a rachunek miesięczny eksploduje z \$2 520 do **\$29 520 / miesiąc**!

Dlatego zasada seniorska jest bezwzględna: **domyślnie tryb rozumowania jest wyłączony lub ustawiony na `low`**, a wyższe poziomy (`medium`/`high`) włączasz wyłącznie na podstawie pomiarów z Evals (Moduł 11) w zadaniach wymagających wielokrokowej logiki: generowanie złożonych zapytań SQL (Moduł 7), planowanie wielokrokowego agenta, analiza sprzecznych paragrafów umowy albo debugowanie trudnego kodu. W prostej ekstrakcji numeru faktury, streszczaniu czy klasyfikacji 4 kategorii wysoki budżet myślenia przepala budżet bez zauważalnego wzrostu jakości.

## 2. Jak działa *Constrained Decoding* i dlaczego kolejność pól ma znaczenie

Skąd bierze się gwarancja, że w trybie *Structured Outputs* (`response_format={"type": "json_schema", "json_schema": {"strict": True, ...}}` u OpenAI, `output_config` / ścisłe schematy narzędzi w Anthropic, `response_mime_type="application/json"` + `response_schema` w Gemini) model **nie może** wygenerować niepoprawnej składni JSON ani wymyślić nieistniejącej kategorii?

Pod spodem silnik inferencji dostawcy (i lokalne serwery jak `vLLM` / `llama-server`) kompiluje Twój `JSON Schema` wygenerowany przez `Pydantic v2` do **deterministycznego automatu skończonego (FSM)** lub gramatyki bezkontekstowej. Na każdym kroku generacji — zanim nastąpi losowanie kolejnego tokenu ze słownika 100 000 tokenów — serwer nakłada na wektor prawdopodobieństw (*logits*) **maskę bitową**: wszystkie tokeny, które w bieżącym stanie JSON złamałyby schemat (np. znak `` ` ``, brakujący cudzysłów, nazwa spoza `Literal["P0", "P1", "P2", "P3"]`), dostają wartość $-\infty$ (prawdopodobieństwo równe dokładnie `0`). Model fizycznie może wybierać wyłącznie spośród tokenów legalnych dla Twojego schematu!

Tu kryje się niezwykle ważny trik projektowy wynikający bezpośrednio z autoregresyjnej natury LLM (generowanie token po tokenie od lewej do prawej): **kolejność pól w klasie `Pydantic` ma bezpośredni wpływ na jakość decyzji modelu!**

Porównaj dwa schematy:
- ❌ **Zła kolejność:** najpierw `priorytet: Literal["P0", "P1", "P2", "P3"]`, a dopiero na końcu `uzasadnienie: str`. Model musi strzelić etykietę `P0` lub `P3` w pierwszych 3 tokenach, *zanim* wypisał swoją analizę — a potem w polu `uzasadnienie` już tylko racjonalizuje wcześniej wylosowaną (często błędną) etykietę!
- ✅ **Dobra kolejność (w naszym `OcenaZgloszenia`):** najpierw **`uzasadnienie: str`**, a dopiero po nim `kategoria`, `priorytet` i `wymaga_eskalacji_czlowieka`. Ponieważ `Pydantic v2` i `JSON Schema` zachowują kolejność deklaracji pól klasy, model najpierw wypisuje 1–2 zdania analizy faktów (lekki, tani *Chain-of-Thought* za 30 tokenów bez włączania drogiego trybu *Reasoning*!), a następnie generuje `priorytet` już na podstawie własnej, świeżo zapisanej analizy.

Druga kluczowa zasada projektowania schematu to **jawna obsługa braku danych**: dla pola `numer_faktury: str | None = None` w opisie `Field(description=...)` zawsze dopisuj explicite *„zwróć `null`, jeśli brak w tekście”*, a w enumeracjach (`Literal[...]`) zostawiaj wartość ucieczkową `"nieznane"`. Bez opcji `None` i `"nieznane"` ograniczenie gramatyczne *zmusi* model do zmyślenia nieistniejącego numeru faktury, bo gramatyka nie pozwoli mu zostawić pola pustego!

## 3. Dwie awarie, których *Constrained Decoding* NIE wyeliminuje

Wielu programistów zakłada błędnie, że `strict: True` oznacza „można bezpiecznie wołać `json.loads()` bez sprawdzania niczego więcej”. W produkcji *Structured Outputs* nadal może nie zwrócić poprawnego obiektu w **dwóch** zupełnie legalnych sytuacjach, które musisz jawnie obsłużyć w kodzie:

1. **Odmowa bezpieczeństwa (`message.refusal`):** jeśli użytkownik wyśle treść naruszającą politykę bezpieczeństwa dostawcy, model zrywa gramatykę JSON, ustawia `content = None` i wypełnia pole `message.refusal` tekstem wyjaśnienia. Jeśli tego nie sprawdzisz, dostaniesz `TypeError` albo `ValidationError` zamiast czystego komunikatu biznesowego `BladOdmowyModelu`.
2. **Ucięcie w połowie generacji (`finish_reason == "length"`):** maska gramatyczna pilnuje poprawności każdego kolejnego tokenu, ale **nie potrafi przewidzieć**, czy wyznaczony przez Ciebie limit `max_tokens` skończy się w środku napisu `"uzasadnienie"`. Gdy licznik osiągnie `max_tokens`, serwer po prostu przerywa generację i zwraca niekompletny napis `'{"uzasadnienie": "Ucięty w połowie JSON'` wraz z `finish_reason == "length"`. Jeśli nie sprawdzisz `finish_reason` **przed** walidacją Pydantic, zobaczysz w logach mylący błąd `Invalid JSON: EOF while parsing a string` i stracisz czas na poprawianie promptu zamiast podnieść `max_tokens`!

> **W produkcji:** Zawsze sprawdzaj w kolejności: (1) `if wybor.message.refusal:` → `BladOdmowyModelu`, (2) `if wybor.finish_reason == "length":` → `BladUcieciaOdpowiedzi` (które możesz opcjonalnie ponowić z 2× wyższym `max_tokens`), (3) dopiero wtedy `Model.model_validate_json(content)`. Dodatkowo pamiętaj, że tryb `strict: True` u OpenAI wymaga w obiekcie schematu jawnego `"additionalProperties": False` oraz listy wszystkich pól w `"required"`.

## 4. Kompletny kod, weryfikacja i test mutacyjny

Poniżej znajdują się kompletne pliki z katalogu `code/02-structured-outputs/`. Zauważ, że kod korzysta z oficjalnych typów `ResponseFormatJSONSchema` i `ChatCompletionSystemMessageParam` z `openai 3.76.1`, przechodząc `mypy --strict` bez ani jednego `# type: ignore`.

```toml
# plik: 02-structured-outputs/pyproject.toml
[project]
name = "m05-structured-outputs"
version = "0.1.0"
description = "Moduł 5, Lekcja 2: Reasoning Models, Structured Outputs, obsługa ucięć i odmów."
requires-python = ">=3.12"
dependencies = [
    "openai>=1.60.0",
    "pydantic>=2.10.0",
]

[dependency-groups]
dev = [
    "mypy>=1.14.0",
    "pytest>=8.3.0",
    "pytest-asyncio>=0.25.0",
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
asyncio_mode = "auto"
asyncio_default_fixture_loop_scope = "function"
```

```python
# plik: 02-structured-outputs/structured_client.py
"""Niezawodne Structured Outputs (Pydantic v2 + OpenAI SDK) oraz budżety Reasoning Models."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import httpx2
import openai
from openai.types.chat import ChatCompletionSystemMessageParam, ChatCompletionUserMessageParam
from openai.types.shared_params import ResponseFormatJSONSchema
from pydantic import BaseModel, ConfigDict, Field, ValidationError


class BladOdmowyModelu(RuntimeError):
    """Model odmówił wygenerowania struktury (pole `refusal` z polityki bezpieczeństwa)."""


class BladUcieciaOdpowiedzi(RuntimeError):
    """Odpowiedź została ucięta przed zamknięciem JSON-a (`finish_reason == 'length'`)."""


class OcenaZgloszenia(BaseModel):
    """Schemat Structured Output zaprojektowany pod generację autoregresyjną.

    Kluczowa zasada: pole `uzasadnienie` stoi PRZED polem `kategoria` i `priorytet`,
    dzięki czemu model najpierw analizuje fakty, a dopiero potem generuje etykietę.
    """

    model_config = ConfigDict(extra="forbid")

    uzasadnienie: str = Field(
        min_length=10,
        description="Krótka analiza faktów ze zgłoszenia (1-2 zdania) poprzedzająca decyzję.",
    )
    kategoria: Literal["awaria_produkcyjna", "platnosci", "pytanie_ogolne", "nieznane"]
    priorytet: Literal["P0", "P1", "P2", "P3"]
    numer_faktury: str | None = Field(
        default=None,
        description="Wyłącznie jawnie podany numer faktury; null jeśli brak w tekście.",
    )
    wymaga_eskalacji_czlowieka: bool


@dataclass(frozen=True, slots=True)
class KonfiguracjaRozumowania:
    """Ujednolicona mapa parametrów budżetu myślenia dla 3 dostawców Frontier."""

    dostawca: Literal["openai", "anthropic", "google"]
    poziom: Literal["brak", "niski", "sredni", "wysoki"]

    def parametry_dostawcy(self) -> dict[str, object]:
        if self.dostawca == "openai":
            mapa = {"brak": None, "niski": "low", "sredni": "medium", "wysoki": "high"}
            effort = mapa[self.poziom]
            return {} if effort is None else {"reasoning_effort": effort}
        if self.dostawca == "anthropic":
            budzety = {"brak": 0, "niski": 1024, "sredni": 4096, "wysoki": 12_000}
            tok = budzety[self.poziom]
            return (
                {"thinking": {"type": "disabled"}}
                if tok == 0
                else {"thinking": {"type": "enabled", "budget_tokens": tok}}
            )
        budzety_g = {"brak": 0, "niski": 1024, "sredni": 4096, "wysoki": 16_384}
        return {"thinking_config": {"thinking_budget": budzety_g[self.poziom]}}


def zbuduj_response_format_openai(model_cls: type[BaseModel]) -> ResponseFormatJSONSchema:
    """Tworzy obiekt `response_format` typu `json_schema` w trybie `strict: True`."""
    schemat = model_cls.model_json_schema()
    schemat["additionalProperties"] = False
    return {
        "type": "json_schema",
        "json_schema": {
            "name": model_cls.__name__,
            "strict": True,
            "schema": schemat,
        },
    }


async def klasyfikuj_zgloszenie_openai(
    tresc_zgloszenia: str,
    *,
    api_key: str,
    model: str = "gpt-4.1",
    max_tokens: int = 400,
    http_client: httpx2.AsyncClient | None = None,
) -> OcenaZgloszenia:
    """Wywołuje OpenAI ze ścisłym JSON Schema i jawnie obsługuje `refusal` oraz `length`."""
    klient = openai.AsyncOpenAI(api_key=api_key, max_retries=0, http_client=http_client)
    odp = await klient.chat.completions.create(
        model=model,
        temperature=0.0,
        max_tokens=max_tokens,
        response_format=zbuduj_response_format_openai(OcenaZgloszenia),
        messages=[
            ChatCompletionSystemMessageParam(
                role="system",
                content=(
                    "Klasyfikuj zgłoszenia B2B wyłącznie na podstawie podanej treści. "
                    "Nigdy nie zgaduj numeru faktury — zwróć null, jeśli go nie ma."
                ),
            ),
            ChatCompletionUserMessageParam(role="user", content=tresc_zgloszenia),
        ],
    )

    wybor = odp.choices[0]
    if wybor.message.refusal:
        raise BladOdmowyModelu(f"Model odmówił odpowiedzi: {wybor.message.refusal}")
    if wybor.finish_reason == "length":
        raise BladUcieciaOdpowiedzi(
            f"Odpowiedź została ucięta przy limicie max_tokens={max_tokens} przed domknięciem JSON."
        )

    surowy = wybor.message.content
    if not surowy:
        raise ValueError("Model zwrócił pustą treść odpowiedzi.")

    try:
        return OcenaZgloszenia.model_validate_json(surowy)
    except ValidationError as err:
        raise ValueError(f"Odpowiedź nie spełnia schematu OcenaZgloszenia: {err}") from err
```

```python
# plik: 02-structured-outputs/test_structured_client.py
"""Testy Structured Outputs: poprawna ekstrakcja, refusal, ucięcie length i Reasoning budgets."""

from __future__ import annotations

import json

import httpx2
import pytest

from structured_client import (
    BladOdmowyModelu,
    BladUcieciaOdpowiedzi,
    KonfiguracjaRozumowania,
    OcenaZgloszenia,
    klasyfikuj_zgloszenie_openai,
)


def _odpowiedz_chat(
    *,
    content: str | None,
    finish_reason: str = "stop",
    refusal: str | None = None,
) -> httpx2.Response:
    return httpx2.Response(
        200,
        json={
            "id": "chatcmpl-struct",
            "object": "chat.completion",
            "created": 1735470000,
            "model": "gpt-4.1",
            "choices": [
                {
                    "index": 0,
                    "message": {
                        "role": "assistant",
                        "content": content,
                        "refusal": refusal,
                    },
                    "finish_reason": finish_reason,
                }
            ],
            "usage": {"prompt_tokens": 120, "completion_tokens": 60, "total_tokens": 180},
        },
    )


async def test_ekstrakcja_structured_output_i_kolejnosc_pol_schematu() -> None:
    wyslany_payload: dict[str, object] = {}

    def obsluz(request: httpx2.Request) -> httpx2.Response:
        wyslany_payload.update(json.loads(request.content.decode("utf-8")))
        return _odpowiedz_chat(
            content=json.dumps(
                {
                    "uzasadnienie": (
                        "Klient zgłasza błąd HTTP 500 w bramce płatności dla FV/2026/09."
                    ),
                    "kategoria": "awaria_produkcyjna",
                    "priorytet": "P0",
                    "numer_faktury": "FV/2026/09",
                    "wymaga_eskalacji_czlowieka": True,
                }
            )
        )

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(obsluz)) as client:
        ocena = await klasyfikuj_zgloszenie_openai(
            "Pilne! Błąd 500 przy opłacaniu faktury FV/2026/09.",
            api_key="sk-test",
            http_client=client,
        )

    assert isinstance(ocena, OcenaZgloszenia)
    assert ocena.priorytet == "P0"
    assert ocena.numer_faktury == "FV/2026/09"

    # Weryfikacja kolejności pól w wysłanym JSON Schema: uzasadnienie MUSI być przed kategorią
    rf = wyslany_payload["response_format"]
    assert isinstance(rf, dict)
    klucze_pol = list(rf["json_schema"]["schema"]["properties"].keys())
    assert klucze_pol.index("uzasadnienie") < klucze_pol.index("kategoria")
    assert rf["json_schema"]["strict"] is True


async def test_obsluguje_odmowe_refusal() -> None:
    def obsluz(_: httpx2.Request) -> httpx2.Response:
        return _odpowiedz_chat(content=None, refusal="Nie mogę przetworzyć tej treści.")

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(obsluz)) as client:
        with pytest.raises(BladOdmowyModelu, match="Nie mogę przetworzyć"):
            await klasyfikuj_zgloszenie_openai("treść", api_key="sk-test", http_client=client)


async def test_wykrywa_uciecie_odpowiedzi_finish_reason_length() -> None:
    def obsluz(_: httpx2.Request) -> httpx2.Response:
        return _odpowiedz_chat(
            content='{"uzasadnienie": "Ucięty w połowie JSON',
            finish_reason="length",
        )

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(obsluz)) as client:
        with pytest.raises(BladUcieciaOdpowiedzi, match="max_tokens=50"):
            await klasyfikuj_zgloszenie_openai(
                "długie zgłoszenie",
                api_key="sk-test",
                max_tokens=50,
                http_client=client,
            )


def test_mapowanie_budzetow_reasoning_dla_trzech_dostawcow() -> None:
    assert KonfiguracjaRozumowania("openai", "wysoki").parametry_dostawcy() == {
        "reasoning_effort": "high"
    }
    assert KonfiguracjaRozumowania("anthropic", "sredni").parametry_dostawcy() == {
        "thinking": {"type": "enabled", "budget_tokens": 4096}
    }
    assert KonfiguracjaRozumowania("anthropic", "brak").parametry_dostawcy() == {
        "thinking": {"type": "disabled"}
    }
    assert KonfiguracjaRozumowania("google", "niski").parametry_dostawcy() == {
        "thinking_config": {"thinking_budget": 1024}
    }
```

Wszystkie 4 testy przeszły w `0.89s` z zerem błędów `ruff` i `mypy --strict`. W **teście mutacyjnym** wyłączyliśmy sprawdzanie `if wybor.finish_reason == "length":` — test `test_wykrywa_uciecie_odpowiedzi_finish_reason_length` natychmiast padł, ponieważ zamiast czytelnego `BladUcieciaOdpowiedzi` funkcja rzuciła surowy `ValueError` po `ValidationError: EOF while parsing a string` (szczegóły w [dzienniku weryfikacji](weryfikacja/02-reasoning-models-i-structured-outputs.md)).

> [!NOTE] [TODO: LIVE-API]
> Porównanie na żywo jakości i latencji *Structured Outputs* oraz wpływu `reasoning_effort` / `thinking_budget` na 3 dostawcach Frontier zostało odroczone do Fazy 2 jako pozycja **`API-05-01`** w [TODO_LIVE_API.md](../TODO_LIVE_API.md) (szacowany koszt: ok. \$0,05).

## Ćwiczenia

1. **Zagnieżdżone modele w trybie `strict: True`:** OpenAI `strict: True` wymaga `additionalProperties: false` również w zagnieżdżonych obiektach w sekcji `$defs` schematu JSON. Napisz rekurencyjną funkcję `wymus_strict_rekurencyjnie(schemat: dict[str, object])`, która ustawia `additionalProperties = False` w każdym napotkanym obiekcie `"type": "object"` (zarówno głównym, jak i w `$defs`) oraz wpisuje wszystkie klucze `properties` do `required`.
2. **Automatyczne ponowienie po `BladUcieciaOdpowiedzi`:** Napisz funkcję owijającą `klasyfikuj_z_auto_limitem`, która łapie `BladUcieciaOdpowiedzi` i dokładnie raz ponawia wywołanie z podwojonym `max_tokens` (np. `400 → 800`), ale **nie** ponawia przy `BladOdmowyModelu`. Przetestuj oba przypadki na `httpx2.MockTransport`.
3. **Decyzja architektoniczna (Reasoning vs szybki model):** Masz w systemie dwa kroki: (A) wyciągnięcie NIP-u i kwoty z 1-stronicowej faktury oraz (B) porównanie dwóch 15-stronicowych regulaminów ubezpieczenia i wskazanie ukrytych wyłączeń odpowiedzialności. Wskaż, jaki poziom rozumowania (`brak`/`niski`/`wysoki`) ustawisz dla kroku A i B oraz uzasadnij to ekonomią tokenów i latencją.

<details>
<summary>Rozwiązania referencyjne</summary>

1. **Rekurencyjne wymuszanie `strict: True` na `$defs`:**
   ```python
   def wymus_strict_rekurencyjnie(wezel: object) -> None:
       if isinstance(wezel, dict):
           if wezel.get("type") == "object" and isinstance(wezel.get("properties"), dict):
               wezel["additionalProperties"] = False
               wezel["required"] = list(wezel["properties"].keys())
           for wartosc in wezel.values():
               wymus_strict_rekurencyjnie(wartosc)
       elif isinstance(wezel, list):
           for element in wezel:
               wymus_strict_rekurencyjnie(element)
   ```
   Alternatywnie `openai.lib._pydantic.to_strict_json_schema(Model)` lub metoda `client.beta.chat.completions.parse(..., response_format=OcenaZgloszenia)` wykonują tę transformację automatycznie.

2. **Jednorazowe ponowienie przy ucięciu:**
   - Wywołujesz `klasyfikuj_zgloszenie_openai(..., max_tokens=400)`. W bloku `except BladUcieciaOdpowiedzi:` wywołujesz raz jeszcze z `max_tokens=800`. `BladOdmowyModelu` nie jest łapany — leci wyżej, bo ponowienie z wyższym limitem tokenów nie zmieni decyzji filtra bezpieczeństwa.

3. **Dobór budżetu myślenia dla kroku A i B:**
   - **Krok A (ekstrakcja NIP i kwoty):** `poziom="brak"` na szybkim, tanim modelu (np. `gemini-2.5-flash` lub `gpt-4.1-mini`). Zadanie jest jednoznaczne, wymaga niskiej latencji (< 0,5 s) i niskiego kosztu; tryb *reasoning* podniósłby koszt ~10× bez poprawy trafności.
   - **Krok B (porównanie 15-stronicowych regulaminów i wyłapanie sprzeczności):** `poziom="sredni"` lub `"wysoki"` na modelu rozumującym. Zadanie ma wielokrokowe zależności między paragrafami, występuje rzadziej i wyższy koszt (\$0,05–\$0,15) jest ułamkiem wartości unikniętego błędu prawnego.

</details>

## Ściągawka

| Aspekt | Rekomendacja produkcyjna | Dlaczego |
| :--- | :--- | :--- |
| Kolejność pól w `BaseModel` | Najpierw `uzasadnienie`, potem `decyzja`/`priorytet` | Generacja od lewej do prawej — analiza poprzedza etykietę |
| Brakujące dane w tekście | `str | None = None` + kategoria `"nieznane"` | Bez opcji `null` gramatyka zmusza model do halucynacji |
| Kolejność sprawdzeń odpowiedzi | `refusal` → `finish_reason == "length"` → `model_validate_json` | Odróżnia odmowę polityki i ucięcie od błędu schematu |
| Budżet *Reasoning* | Domyślnie `brak`/`niski`; `wysoki` tylko po dowodzie w Evals | Tokeny myślenia kosztują tyle co output i dodają 10–25 s |

## Podsumowanie

1. Tryb rozumowania (*Reasoning*) jest potężny w zadaniach wielokrokowych, ale ponieważ tokeny myślenia są rozliczane jak drogie tokeny wyjściowe, bezmyślne włączenie go w prostym klasyfikatorze potrafi podnieść rachunek **12-krotnie** (w naszym wyliczeniu z \$2 520 do \$29 520 miesięcznie).
2. *Constrained decoding* gwarantuje poprawność składni JSON Schema przez maskowanie logitów tokenów w locie, ale to **kolejność pól** (`uzasadnienie` przed `decyzja`) i opcje `None`/`"nieznane"` decydują o merytorycznej trafności odpowiedzi.
3. Nawet przy `strict: True` produkcyjny parser musi jawnie obsługiwać `message.refusal` oraz `finish_reason == "length"`, co potwierdziliśmy testami na prawdziwym `openai` SDK i testem mutacyjnym.

---

**Poprzednia lekcja:** [1. Context Engineering: izolacja danych niezaufanych, budżet tokenów i rejestr szablonów `Jinja2`](01-context-engineering-i-wersjonowanie-promptow.md) · **Następny moduł:** [Moduł 6: Produkcyjny RAG — parsowanie dokumentów, hybryda `pgvector` + BM25, `Qdrant` i Rerankery](../06-produkcyjny-rag/README.md) · [Spis treści modułu](README.md) · [Spis treści serii](../README.md)
