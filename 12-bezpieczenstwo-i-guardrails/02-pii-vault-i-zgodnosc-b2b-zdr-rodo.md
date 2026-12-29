---
id: 10-02-pii-vault-i-zgodnosc-b2b-zdr-rodo
title: PII Redaction & Vault oraz ZDR, RODO i EU AI Act w B2B
difficulty: średniozaawansowany
section: Część V — Evals, Obserwowalność i Bezpieczeństwo
prerequisites:
  - 12-bezpieczenstwo-i-guardrails/01-owasp-llm-prompt-injection-i-defense-in-depth.md
---

# 2. PII Redaction & Vault oraz ZDR, RODO i EU AI Act w B2B

## Informacje o module

- **Poziom trudności:** średniozaawansowany.
- **Wymagania wstępne:** [Lekcja 1: OWASP LLM Top 10, Prompt Injection i Defense in Depth](01-owasp-llm-prompt-injection-i-defense-in-depth.md). Nie musisz znać prawa europejskiego — omawiamy wyłącznie konkretne **mechanizmy techniczne i architektoniczne**, których dział bezpieczeństwa i inspektor ochrony danych (IOD) oczekują od inżyniera LLM (ta lekcja nie stanowi porady prawnej).
- **Cele nauki:** po tej lekcji będziesz potrafić:
  1. Zbudować lokalny **PII Redaction & Vault** w Pythonie, który maskuje polskie numery PESEL, NIP, karty płatnicze i adresy e-mail przed wysłaniem zapytania do API chmurowego oraz bezpiecznie odtwarza je w odpowiedzi dla uprawnionego użytkownika.
  2. Wykorzystać matematyczne **sumy kontrolne** (PESEL, NIP mod 11, algorytm Luhna), aby uniknąć masowych fałszywych alarmów (*false positives*) na numerach zamówień i identyfikatorach technicznych.
  3. Zaprojektować architekturę zgodną z wymogami B2B: **Zero Data Retention (ZDR)**, rezydencją danych w UE (EU endpoints / Vertex AI / Bedrock), minimalizacją danych pod RODO oraz dokumentacją techniczną wymaganą przez EU AI Act.

Najczęstszy powód, dla którego projekt AI zatrzymuje się na etapie akceptacji działu bezpieczeństwa (*InfoSec*) w europejskiej firmie, nie dotyczy wcale jakości modelu ani ceny tokenów. Chodzi o jedno proste pytanie: „czy numer PESEL, adres e-mail albo numer karty naszego klienta opuści Unię Europejską i trafi do logów zewnętrznego dostawcy AI?”. Jeśli odpowiesz „chyba nie, bo w regulaminie API napisali, że nie trenują na danych”, audytor natychmiast zablokuje wdrożenie — bo brak treningu nie oznacza braku logowania przez 30 dni pod kątem wykrywania nadużyć (*abuse monitoring*).

Profesjonalny LLM Engineer rozwiązuje ten problem na dwóch uzupełniających się poziomach: **architektonicznym** (dane wrażliwe w ogóle nie opuszczają własnego serwera dzięki wzorcowi *PII Vault*) oraz **infrastrukturalno-kontraktowym** (umowy *Zero Data Retention* i endpointy zlokalizowane w regionach Unii Europejskiej).

## 1. Architektura PII Redaction & Vault i walka z fałszywymi alarmami

Wzorzec **PII Redaction & Vault** (sejf pseudonimizacji) polega na przechwyceniu każdego tekstu wychodzącego z twojej aplikacji do zewnętrznego dostawcy LLM i zastąpieniu wykrytych danych osobowych (*Personally Identifiable Information*) deterministycznymi tokenami zastępczymi ważnymi tylko w ramach jednej sesji lub jednego żądania: np. numer PESEL staje się `<PII_PESEL_1>`, a adres e-mail `<PII_EMAIL_1>`. Mapa powiązań między tokenem a oryginalną wartością zostaje wyłącznie w pamięci twojego backendu (lub zaszyfrowanym Redisie z krótkim TTL, np. 15 minut). Zewnętrzny model LLM doskonale rozumie zdanie „Przygotuj odpowiedź do klienta `<PII_EMAIL_1>` w sprawie wniosku osoby o numerze `<PII_PESEL_1>`”, a gdy odpowiedź wraca, twój serwer podmienia tokeny z powrotem na prawdziwe wartości — wyłącznie dla uprawnionego odbiorcy (w logach i w Langfuse zostaje wersja zanonimizowana!).

```mermaid
flowchart LR
    User["Użytkownik (PESEL, NIP, e-mail)"] --> VaultIn["PIIVault.zanonimizuj()"]
    VaultIn --> API["Chmurowe API LLM (tylko <PII_PESEL_1>)"]
    API --> VaultOut["PIIVault.odtworz()"]
    VaultOut --> User
    VaultIn -.-> Logs["Logi / Langfuse (tylko tokeny)"]
```

Na czym wykłada się większość naiwnych filtrów PII pisanych na szybko wyrażeniami regularnymi? Na **fałszywych alarmach** (*false positives*). Jeśli napiszesz prosty regex `\b\d{11}\b` i nazwiesz go detektorem PESEL, twój filtr zamaskuje każdy 11-cyfrowy numer przesyłki kurierskiej, identyfikator faktury, numer seryjny części i znacznik czasu. Model LLM dostanie poszatkowany tekst pełen `<PII_PESEL_1>` i przestanie odpowiadać poprawnie na zwykłe pytania operacyjne.

Dlatego w produkcji łączysz wyrażenie regularne (szybki kandydat w mikrosekundach) z **matematyczną sumą kontrolną**:
- **PESEL (11 cyfr):** mnożysz pierwsze 10 cyfr przez wagi `(1, 3, 7, 9, 1, 3, 7, 9, 1, 3)` i sprawdzasz, czy `(10 - (suma % 10)) % 10` równa się jedenastej cyfrze. Losowy 11-cyfrowy numer zamówienia ma tylko 10% szans na przypadkowe spełnienie tej sumy (a jeśli dołożysz jeszcze kontrolę zakresu miesiąca i dnia urodzenia, szansa fałszywego alarmu spada poniżej 1%).
- **Polski NIP (10 cyfr):** usuwasz myślniki, mnożysz 9 pierwszych cyfr przez wagi `(6, 5, 7, 2, 3, 4, 5, 6, 7)` i sprawdzasz, czy `suma % 11` nie wynosi `10` i równa się dziesiątej cyfrze.
- **Numer karty płatniczej (13–19 cyfr):** weryfikujesz klasycznym **algorytmem Luhna** (podwajanie co drugiej cyfry od prawej, odejmowanie 9 gdy wynik > 9, suma podzielna przez 10).

Ile kosztuje takie lokalne maskowanie? Czas wykonania wszystkich czterech detektorów w Pythonie dla tekstu o długości 4000 znaków to **poniżej 0,3 milisekundy** i dokładnie **\$0** kosztów API. Kiedy samo maskowanie oparte na regułach i sumach kontrolnych **nie** wystarcza? Gdy musisz dodatkowo maskować **imiona, nazwiska i adresy zamieszkania** w swobodnym tekście — tych nie wykryjesz samym regexem; wtedy dokładasz drugą warstwę lokalnego modelu NER (*Named Entity Recognition*, np. Microsoft Presidio ze `spaCy` `pl_core_news_lg` lub mały lokalny klasyfikator GLiNER działający na CPU/GPU wewnątrz twojego VPC, kosztem ~15–40 ms na zapytanie).

> **Pułapka:** Kolejność uruchamiania detektorów w `zanonimizuj` ma kluczowe znaczenie! Jeśli najpierw uruchomisz detektor 10-cyfrowego NIP albo 11-cyfrowego PESEL na tekście zawierającym 16-cyfrowy numer karty zapisany ciągiem, albo jeśli nie użyjesz granic słowa `\b`, krótszy regex potrafi „wyciąć” środek dłuższego numeru. Zawsze sprawdzaj wzorce od najdłuższych identyfikatorów (karty 13–19 cyfr) do najkrótszych (PESEL 11, NIP 10).

## 2. Implementacja `PIIVault` i testy

Poniżej znajduje się pełna, przetestowana implementacja [pii_vault.py](code/02-pii-vault/pii_vault.py) z wbudowanymi walidatorami sum kontrolnych oraz deterministycznym mapowaniem powtarzających się wartości (jeśli ten sam adres e-mail wystąpi w dokumencie trzy razy, w każdym miejscu dostanie ten sam token `<PII_EMAIL_1>`, dzięki czemu model LLM nadal widzi korelację między zdaniami!).

```python
# plik: 02-pii-vault/pii_vault.py
"""PII Redaction & Vault: anonimizacja PESEL, NIP, kart (Luhn) i e-maili z odtwarzaniem."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_EMAIL_RE = re.compile(r"\b[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}\b")
_PESEL_CANDIDATE_RE = re.compile(r"\b\d{11}\b")
_NIP_CANDIDATE_RE = re.compile(r"\b(?:\d{3}-\d{3}-\d{2}-\d{2}|\d{3}-\d{2}-\d{2}-\d{3}|\d{10})\b")
_CARD_CANDIDATE_RE = re.compile(r"\b(?:\d[ -]?){13,19}\b")


def poprawny_pesel(numer: str) -> bool:
    """Weryfikuje 11-cyfrowy numer PESEL polską sumą kontrolną."""
    if len(numer) != 11 or not numer.isdigit():
        return False
    wagi = (1, 3, 7, 9, 1, 3, 7, 9, 1, 3)
    suma = sum(int(cyfra) * waga for cyfra, waga in zip(numer[:10], wagi, strict=True))
    kontrolna = (10 - (suma % 10)) % 10
    return kontrolna == int(numer[10])


def poprawny_nip(numer: str) -> bool:
    """Weryfikuje 10-cyfrowy polski NIP (po usunięciu myślników) sumą kontrolną mod 11."""
    cyfry = numer.replace("-", "")
    if len(cyfry) != 10 or not cyfry.isdigit():
        return False
    wagi = (6, 5, 7, 2, 3, 4, 5, 6, 7)
    suma = sum(int(c) * w for c, w in zip(cyfry[:9], wagi, strict=True))
    kontrolna = suma % 11
    return kontrolna != 10 and kontrolna == int(cyfry[9])


def poprawna_karta_luhn(numer: str) -> bool:
    """Weryfikuje numer karty płatniczej (13-19 cyfr) algorytmem Luhna."""
    cyfry = [int(c) for c in numer if c.isdigit()]
    if not (13 <= len(cyfry) <= 19):
        return False
    suma = 0
    for indeks, cyfra in enumerate(reversed(cyfry)):
        if indeks % 2 == 1:
            podwojona = cyfra * 2
            suma += podwojona - 9 if podwojona > 9 else podwojona
        else:
            suma += cyfra
    return suma % 10 == 0


@dataclass(slots=True)
class PIIVault:
    """Sejf mapujący wrażliwe dane na deterministyczne tokeny zastępcze w ramach jednej sesji."""

    _token_do_wartosci: dict[str, str] = field(default_factory=dict)
    _wartosc_do_tokenu: dict[str, str] = field(default_factory=dict)
    _liczniki: dict[str, int] = field(default_factory=dict)

    def _zarejestruj(self, typ: str, oryginal: str) -> str:
        klucz = f"{typ}:{oryginal}"
        if klucz in self._wartosc_do_tokenu:
            return self._wartosc_do_tokenu[klucz]
        numer = self._liczniki.get(typ, 0) + 1
        self._liczniki[typ] = numer
        token = f"<PII_{typ}_{numer}>"
        self._wartosc_do_tokenu[klucz] = token
        self._token_do_wartosci[token] = oryginal
        return token

    def zanonimizuj(self, tekst: str) -> str:
        """Zastępuje wykryte dane PII (karta, PESEL, NIP, e-mail) bezpiecznymi tokenami."""

        def zamien_karte(m: re.Match[str]) -> str:
            wartosc = m.group(0).strip()
            return self._zarejestruj("CARD", wartosc) if poprawna_karta_luhn(wartosc) else wartosc

        def zamien_pesel(m: re.Match[str]) -> str:
            wartosc = m.group(0)
            return self._zarejestruj("PESEL", wartosc) if poprawny_pesel(wartosc) else wartosc

        def zamien_nip(m: re.Match[str]) -> str:
            wartosc = m.group(0)
            return self._zarejestruj("NIP", wartosc) if poprawny_nip(wartosc) else wartosc

        def zamien_email(m: re.Match[str]) -> str:
            return self._zarejestruj("EMAIL", m.group(0))

        # Kolejność ma znaczenie: najpierw karty (13-19 cyfr), potem PESEL (11), NIP (10)
        wynik = _CARD_CANDIDATE_RE.sub(zamien_karte, tekst)
        wynik = _PESEL_CANDIDATE_RE.sub(zamien_pesel, wynik)
        wynik = _NIP_CANDIDATE_RE.sub(zamien_nip, wynik)
        wynik = _EMAIL_RE.sub(zamien_email, wynik)
        return wynik

    def odtworz(self, tekst: str) -> str:
        """Odtwarza oryginalne wartości PII dla uprawnionego odbiorcy końcowego."""
        wynik = tekst
        for token, oryginal in self._token_do_wartosci.items():
            wynik = wynik.replace(token, oryginal)
        return wynik

    @property
    def liczba_wykrytych(self) -> int:
        return len(self._token_do_wartosci)
```

W testach [test_pii_vault.py](code/02-pii-vault/test_pii_vault.py) używamy wyłącznie syntetycznych numerów spełniających sumy kontrolne i weryfikujemy trzy rzeczy: skuteczność maskowania, brak fałszywych alarmów dla numerów o błędnej sumie kontrolnej oraz spójność tokenów przy powtórzeniach i różnych formatach zapisu NIP.

```python
# plik: 02-pii-vault/test_pii_vault.py
"""Testy walidatorów sum kontrolnych (PESEL, NIP, Luhn) oraz sejfu PIIVault."""

from __future__ import annotations

import pytest

from pii_vault import PIIVault, poprawna_karta_luhn, poprawny_nip, poprawny_pesel

# Syntetyczne, wygenerowane numery z poprawną sumą kontrolną (nie należą do prawdziwych osób/firm)
SYNTETYCZNY_PESEL = "90010112349"
SYNTETYCZNY_NIP = "123-456-32-18"
SYNTETYCZNA_KARTA = "4111 1111 1111 1111"


def test_walidacja_sum_kontrolnych_pesel_nip_luhn() -> None:
    assert poprawny_pesel(SYNTETYCZNY_PESEL) is True
    assert poprawny_pesel("90010112340") is False  # błędna cyfra kontrolna
    assert poprawny_nip(SYNTETYCZNY_NIP) is True
    assert poprawny_nip("123-456-32-19") is False
    assert poprawna_karta_luhn(SYNTETYCZNA_KARTA) is True
    assert poprawna_karta_luhn("4111 1111 1111 1112") is False


def test_pii_vault_maskuje_i_deterministycznie_odtwarza_wszystkie_typy() -> None:
    vault = PIIVault()
    wejscie = (
        f"Klient PESEL {SYNTETYCZNY_PESEL}, NIP {SYNTETYCZNY_NIP}, "
        f"karta {SYNTETYCZNA_KARTA}, kontakt jan.kowalski@example.com."
    )
    zanonimizowane = vault.zanonimizuj(wejscie)

    # Żadna wrażliwa wartość nie ma prawa opuścić naszego serwera do API LLM!
    assert SYNTETYCZNY_PESEL not in zanonimizowane
    assert SYNTETYCZNY_NIP not in zanonimizowane
    assert SYNTETYCZNA_KARTA not in zanonimizowane
    assert "jan.kowalski@example.com" not in zanonimizowane
    assert vault.liczba_wykrytych == 4

    # Symulacja odpowiedzi z LLM operującej wyłącznie na tokenach zastępczych
    odpowiedz_llm = "Potwierdzono zlecenie dla <PII_PESEL_1>, wyślij kopię na <PII_EMAIL_1>."
    odtworzone = vault.odtworz(odpowiedz_llm)
    assert SYNTETYCZNY_PESEL in odtworzone
    assert "jan.kowalski@example.com" in odtworzone


def test_pii_vault_nie_maskuje_falszywych_alarmow_bez_sumy_kontrolnej() -> None:
    vault = PIIVault()
    tekst = "Numer zamówienia 90010112340 oraz identyfikator partii 1234563219."
    wynik = vault.zanonimizuj(tekst)
    assert wynik == tekst
    assert vault.liczba_wykrytych == 0


@pytest.mark.parametrize("powtorzenia", [2, 3])
def test_powtarzajacy_sie_email_dostaje_ten_sam_token(powtorzenia: int) -> None:
    vault = PIIVault()
    tekst = " ".join(["biuro@example.org"] * powtorzenia)
    wynik = vault.zanonimizuj(tekst)
    assert wynik.count("<PII_EMAIL_1>") == powtorzenia
    assert vault.liczba_wykrytych == 1


@pytest.mark.parametrize(
    "wariant_nip",
    ["1234563218", "123-456-32-18", "123-45-63-218"],
)
def test_pii_vault_obsluguje_rozne_formaty_nip(wariant_nip: str) -> None:
    vault = PIIVault()
    wynik = vault.zanonimizuj(f"Faktura dla NIP {wariant_nip}.")
    assert wariant_nip not in wynik
    assert "<PII_NIP_1>" in wynik
    assert vault.odtworz(wynik) == f"Faktura dla NIP {wariant_nip}."
```

## 3. ZDR, rezydencja danych w UE, RODO i EU AI Act w praktyce inżynierskiej

Kiedy wdrażasz system LLM w firmie B2B na terenie Unii Europejskiej, musisz znać cztery konkretne pojęcia z pogranicza architektury i zgodności regulacyjnej (poniższy opis dotyczy wyłącznie **mechanizmów technicznych i dokumentacyjnych**, a każdą decyzję prawną ostatecznie zatwierdza dział prawny / IOD klienta):

1. **Zero Data Retention (ZDR):** standardowe komercyjne API (OpenAI, Anthropic, Google) nie używają danych z płatnego API do trenowania modeli, ale domyślnie przechowują logi zapytań przez ok. 30 dni w celu wykrywania nadużyć (*abuse monitoring*). W branżach regulowanych (finanse, medycyna, prawo) to za długo. Klienci enterprise podpisują aneks **ZDR**, w którym dostawca wyłącza zapisywanie treści promptów i odpowiedzi na dysk po zakończeniu żądania. Uwaga architektoniczna: aktywne ZDR zazwyczaj wyłącza część funkcji stanowych u dostawcy (np. trwałe przechowywanie wątków *Threads* albo część endpointów zarządzanych po stronie dostawcy) — dlatego trzymanie stanu konwersacji i checkpointów u siebie (jak zrobiliśmy w LangGraph w Module 9) daje ci pełną kompatybilność z ZDR.
2. **Rezydencja danych w UE (*EU Data Residency*):** zamiast wysyłać ruch na domyślny globalny endpoint w USA, konfigurujesz regionalne endpointy UE: **Google Cloud Vertex AI** (`europe-west4` / `europe-central2` w Warszawie dla Gemini i Claude), **AWS Bedrock** (`eu-central-1` we Frankfurcie dla Claude) lub **Azure OpenAI / OpenAI EU residency** (regiony Sweden Central / Frankfurt). Z perspektywy kodu w Pythonie sprowadza się to do parametru `base_url` lub regionu klienta SDK.
3. **Mechanizmy techniczne pod RODO:** zasada minimalizacji danych realizowana jest przez nasz `PIIVault` przed wyjściem do API, zasada ograniczenia przechowywania przez krótkie TTL w Redisie i retencję trace'ów w self-hosted Langfuse, a „prawo do usunięcia danych” wymaga możliwości inkrementalnego kasowania wszystkich chunków konkretnego dokumentu/użytkownika z `pgvector`/Qdrant po `doc_id` lub `user_id` (co zbudowaliśmy już w Module 6 i 7).
4. **Dokumentacja techniczna pod EU AI Act:** unijne rozporządzenie AI Act kategoryzuje systemy według poziomu ryzyka (od niedopuszczalnego, przez wysokie ryzyko — np. automatyczna selekcja kandydatów HR, scoring kredytowy, diagnostyka medyczna — aż po obowiązki przejrzystości dla czatbotów). Jako inżynier LLM nie piszesz opinii prawnych, ale dostarczasz cztery twarde artefakty techniczne, których audytor wymaga w dokumentacji systemu: **rejestr wersji modeli i promptów** (nasz Moduł 5 i 10), **raport z ewaluacji i testów red-teamingowych** (Moduł 11 i 11), **niezmienny dziennik audytowy decyzji i akcji narzędzi** (OTel/Langfuse) oraz **mechanizm nadzoru człowieka** (*Human Oversight* — nasza bramka HITL dla decyzji wysokiego ryzyka).

> **W produkcji:** Zawsze przechowuj w repozytorium krótki dokument **Model & System Card** (1–2 strony Markdowna) opisujący: cel systemu, użyte modele i region przetwarzania, jawne ograniczenia (do czego systemu **nie** wolno używać), mechanizmy HITL oraz ostatni wynik bramki Evals. Na rozmowach rekrutacyjnych na stanowiska Senior AI Engineer wspomnienie o *ZDR*, *EU Data Residency* i *System Card* natychmiast odróżnia kandydata z doświadczeniem komercyjnym od autora hobbystycznych projektów.

## Ćwiczenia

1. **Rozszerzenie `PIIVault` o polski IBAN:** Polskie numery kont bankowych (NRB/IBAN) składają się z 26 cyfr (opcjonalnie poprzedzonych `PL`), a ich poprawność weryfikuje się przeniesieniem `PL` + 2 pierwszych cyfr na koniec (zamieniając `P=25, L=21`) i sprawdzeniem warunku `int(ciag) % 97 == 1`. Dopisz funkcję `poprawny_polski_iban` i podłącz ją do `PIIVault`.
2. **Projekt zgodności B2B:** Europejski bank chce wdrożyć asystenta RAG dla doradców klienta, który analizuje wnioski kredytowe zawierające PESEL i historię transakcji. Zaproponuj 4 konkretne decyzje techniczne (hosting modelu, obsługa PII, stan konwersacji, nadzór człowieka), które pozwolą przejść audyt InfoSec.

<details><summary>Rozwiązania referencyjne</summary>

1. Funkcja weryfikacji:
   ```python
   def poprawny_polski_iban(numer: str) -> bool:
       czysty = numer.replace(" ", "").upper()
       if czysty.startswith("PL"):
           czysty = czysty[2:]
       if len(czysty) != 26 or not czysty.isdigit():
           return False
       przestawiony = czysty[2:] + "2521" + czysty[:2]
       return int(przestawiony) % 97 == 1
   ```
   W `zanonimizuj` umieść detektor IBAN **przed** kartami płatniczymi (bo 26 cyfr jest dłuższe niż 13–19 cyfr karty!).
2. Cztery decyzje: (1) wywołania modeli wyłącznie przez regionalny endpoint w UE (np. Vertex AI `europe-central2` / Bedrock `eu-central-1` z umową ZDR) albo własny klaster `vLLM` on-premise; (2) obowiązkowy `PIIVault` + lokalny NER przed wysłaniem kontekstu do LLM, brak surowego PII w logach/Langfuse; (3) stan sesji i baza wektorowa w całości wewnątrz bankowego VPC z twardym pre-filteringiem RBAC/ACL; (4) system działa wyłącznie jako wsparcie doradcy (brak automatycznego odrzucania/akceptacji wniosku — twardy HITL i ślad audytowy każdej sugestii).

</details>

## Ściągawka

| Wymóg B2B | Mechanizm techniczny | Gdzie w architekturze |
| :--- | :--- | :--- |
| Ochrona PESEL/NIP/kart | `PIIVault` + sumy kontrolne (PESEL, NIP mod 11, Luhn) | Bramka przed wyjściem do API LLM |
| Brak 30-dniowych logów u dostawcy | Umowa Zero Data Retention (ZDR) + własny stan sesji | Kontrakt API + checkpointy lokalne |
| Dane zostają w UE | Vertex AI EU / AWS Bedrock EU / Azure EU / self-hosted `vLLM` | Konfiguracja `base_url` / regionu |
| EU AI Act / Audyt | Wersjonowanie promptów, raport Evals, OTel audit log, HITL | CI/CD + Langfuse + System Card |

## Podsumowanie

1. Wzorzec **PII Redaction & Vault** pozwala korzystać z modeli Frontier bez wysyłania wrażliwych numerów PESEL, NIP, kart i adresów e-mail poza własną infrastrukturę.
2. Łączenie szybkich wyrażeń regularnych z **matematycznymi sumami kontrolnymi** (PESEL, NIP, Luhn) oraz właściwą kolejnością dopasowań (od najdłuższych identyfikatorów) eliminuje fałszywe alarmy niszczące jakość odpowiedzi.
3. Wdrożenia B2B w Europie wymagają połączenia technicznych zabezpieczeń (PII Vault, RBAC, HITL, ślad audytowy) z odpowiednią konfiguracją dostawcy (ZDR + region UE) i rzetelną dokumentacją systemu.

---

**Poprzednia lekcja:** [1. OWASP LLM Top 10, Prompt Injection i Defense in Depth](01-owasp-llm-prompt-injection-i-defense-in-depth.md) · **Następny moduł:** [Moduł 13: Fine-tuning w chmurze, Destylacja (Frontier → Cheap/Fast) i DPO / GRPO](../13-finetuning-destylacja-chmura/README.md) · [Spis treści modułu](README.md) · [Spis treści serii](../README.md)
