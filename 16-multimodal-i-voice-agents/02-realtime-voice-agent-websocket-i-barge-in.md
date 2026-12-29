---
id: 13-02-realtime-voice-agent-websocket-i-barge-in
title: Realtime Voice Agent: budżet latencji < 800 ms, WebSocket i barge-in
difficulty: zaawansowany
section: Część VI — Fine-tuning, Serving GPU i Multimodalność / Voice
prerequisites:
  - 16-multimodal-i-voice-agents/01-vision-ekstrakcja-faktur-i-budzet-tokenow-obrazu.md
---

# 2. Realtime Voice Agent: budżet latencji < 800 ms, WebSocket i barge-in

## Informacje o module

- **Poziom trudności:** zaawansowany.
- **Wymagania wstępne:** [Lekcja 1: Vision API](01-vision-ekstrakcja-faktur-i-budzet-tokenow-obrazu.md) oraz [Moduł 2: `asyncio` i `FastAPI`](../02-python-async-fastapi-dane/README.md).
- **Cele nauki:** po tej lekcji będziesz potrafić:
  1. Porównać architekturę **kaskadową** (VAD → streaming STT → streaming LLM → streaming TTS) z natywnymi **Speech-to-Speech API** (OpenAI Realtime / Gemini Live) pod kątem latencji, kosztu i kontroli.
  2. Rozpisać twardy **budżet latencji poniżej 800 ms** i zaimplementować strumieniowe buforowanie zdań (`buforuj_zdania`) dla TTS.
  3. Zbudować dwukierunkowy serwer **FastAPI WebSocket** z natychmiastowym przerywaniem wypowiedzi bota (**barge-in**).

W interfejsie czatu tekstowego opóźnienie 1,5 sekundy jest ledwie zauważalne — użytkownik widzi wskaźnik pisania i spokojnie czeka. W rozmowie telefonicznej opóźnienie powyżej **1 000 ms** błyskawicznie psuje całą interakcję: człowiek myśli, że połączenie się zerwało, mówi „halo?”, dokładnie w tym samym momencie bot zaczyna odpowiadać i obaj wchodzą sobie w słowo. Z badań nad naturalnym dialogiem ludzkim wynika, że przerwa między turami dwóch rozmówców wynosi średnio 200–500 ms.

Dlatego budowa produkcyjnych agentów głosowych (*Realtime Voice Agents*) rządzi się twardym **budżetem czasu rzeczywistego**:
- **Latencja *voice-to-voice* (od końca wypowiedzi użytkownika do pierwszej sylaby odpowiedzi bota):** docelowo **< 800 ms** (klasa premium: `< 500 ms`).
- **Czas reakcji na przerwanie (*barge-in*):** gdy użytkownik wejdzie botowi w słowo, głośnik musi zamilknąć w **< 150 ms**, a serwer musi natychmiast anulować bieżącą generację LLM i TTS, żeby nie marnować tokenów i nie dokończyć przerwanej wypowiedzi.

## 1. Kaskada niskolatencyjna kontra natywne Speech-to-Speech API

Na rynku produkcyjnym konkurują dziś dwie główne architektury, a wybór między nimi jest jedną z najczęstszych decyzji na rozmowach *System Design* (Moduł 18):

```mermaid
flowchart LR
    subgraph Kaskada["Architektura kaskadowa (~650-800 ms)"]
        VAD["VAD (Silero)"] --> STT["Streaming STT (Deepgram)"]
        STT --> LLM["Streaming LLM (zdania)"]
        LLM --> TTS["Streaming TTS (ElevenLabs/Cartesia)"]
    end
    subgraph Native["Native Speech-to-Speech (~300-450 ms)"]
        AudioIn["Audio PCM (WebSocket/WebRTC)"] --> S2S["OpenAI Realtime / Gemini Live"]
        S2S --> AudioOut["Audio PCM + Tool Calls"]
    end
```

1. **Architektura kaskadowa (VAD → streaming STT → streaming LLM → streaming TTS):**
   - *Zalety:* masz 100% kontroli nad każdym ogniwem — możesz użyć najlepszego polskiego modelu TTS, dowolnego modelu LLM z własnym RAG/RBAC (Moduł 7), deterministycznego `PIIVault` między STT a LLM (Moduł 12 — numer PESEL podyktowany przez pacjenta znika zanim trafi do modelu!) oraz kompletnej, audytowalnej transkrypcji tekstowej. Koszt minuty rozmowy jest zazwyczaj **3–5× niższy** (~ \$0,04–\$0,08/min) niż w modelach natywnych audio-to-audio.
   - *Kompromis:* skumulowana latencja 4 ogniw wynosi zwykle 650–800 ms, a model LLM nie „słyszy” bezpośrednio tonu głosu (np. irytacji czy ironii), bo widzi tylko tekst transkrypcji.
2. **Natywne Speech-to-Speech (OpenAI Realtime API / Gemini Multimodal Live API):**
   - *Zalety:* pojedynczy model multimodalny przyjmuje ramki audio PCM bezpośrednio na wejściu i emituje audio na wyjściu, osiągając fenomenalną latencję **300–450 ms**, naturalne wyczucie emocji, akcentu oraz płynne przerwania i wywołania narzędzi w trakcie mówienia.
   - *Kompromis:* wyższy koszt za minutę audio (~ \$0,15–\$0,30/min), brak prostego miejsca na deterministyczne maskowanie PII *przed* modelem oraz trudniejsza ewaluacja i powtarzalność regresji w CI.

### Transport sieciowy w produkcji: WebRTC (`LiveKit Agents` / `Pipecat`) kontra WebSocket
Warto dobrze rozumieć różnicę między warstwą transportową dla klienta końcowego a mostkiem serwerowym:
- **WebSocket (TCP — jak w naszym przykładzie `FastAPI` poniżej):** świetny do testów integracyjnych, nauki mechaniki `barge-in` oraz stabilnych połączeń **serwer–serwer** (np. mostek między serwerem AI a centralą telefoniczną Twilio / SIP / Vonage w centrum danych).
- **WebRTC (UDP — standard produkcyjny dla przeglądarki i aplikacji mobilnej):** na łączu GSM/LTE/Wi-Fi pojedynczy zgubiony pakiet w TCP/WebSocket wstrzymuje cały strumień audio (*head-of-line blocking*), powodując nagłe skoki latencji o 1–2 sekundy! **WebRTC** przesyła klatki audio po UDP (zgubiona 20-milisekundowa ramka jest po prostu pomijana/maskowana zamiast zatrzymywać rozmowę), ma wbudowane sprzętowe tłumienie echa (**AEC — *Acoustic Echo Cancellation***, bez którego mikrofon zbiera głos samego bota i wywołuje fałszywy *barge-in*!) i redukcję szumów. W ekosystemie Pythona w 2026 roku standardem produkcyjnym do orkiestracji kaskady i WebRTC są frameworki **LiveKit Agents** oraz **Pipecat**.

## 2. Budżet latencji < 800 ms, buforowanie zdań i *barge-in*

Jak zmieścić całą 4-etapową kaskadę w **< 800 ms**? Wyłącznie przez **równoległe strumieniowanie potokowe (*pipelining*)** każdego ogniwa:
- **VAD + wykrywanie końca tury (*Endpointing / Semantic Turn Detection*):** ok. **150–200 ms**. Zbyt krótki próg ciszy (np. 100 ms) sprawi, że bot będzie przerywał użytkownikowi, gdy ten nabiera powietrza w środku zdania; zbyt długi (800 ms) zepsuje płynność. Nowoczesne systemy (np. *LiveKit Turn Detector*) łączą sygnał akustyczny Silero VAD z lekkim klasyfikatorem tekstowym oceniającym, czy wypowiedź jest gramatycznie dokończona (*„Chciałbym sprawdzić zamówienie numer...”* → czekaj!).
- **Streaming STT (finalizacja ostatniego słowa):** ~**100–150 ms** (bo wcześniejsze słowa były transkrybowane na bieżąco w trakcie mówienia).
- **LLM TTFT + pierwsze krótkie zdanie (8–12 słów):** ~**250–300 ms** (dlatego prompt systemowy agenta głosowego wyraźnie nakazuje krótkie, konwersacyjne zdania bez list punktowanych i bez Markdowna `**`!).
- **Streaming TTS (TTFA — *Time To First Audio* dla 1. zdania):** ~**100–150 ms**.
- **Suma:** `180 + 120 + 280 + 120 = 700 ms`!

Gdybyś zamiast tego czekał na pełną 4-zdaniową odpowiedź LLM (np. 2 400 ms), zanim wyślesz tekst do TTS, całkowite opóźnienie przekroczyłoby **3 sekundy**. Dlatego funkcja `buforuj_zdania` w [voice_server.py](code/02-realtime-voice-ws/voice_server.py) przechwytuje tokeny ze strumienia LLM i natychmiast emituje każde zamknięte zdanie (`.`, `?`, `!`) do silnika TTS — podczas gdy użytkownik słucha zdania 1, LLM już generuje zdanie 2!

### Mechanika *barge-in* i obsługa narzędzi w trakcie rozmowy
Gdy detektor VAD po stronie klienta usłyszy głos użytkownika podczas odtwarzania bota, wysyła natychmiast lekką ramkę sterującą `{"type": "barge_in"}`:
1. Serwer wywołuje `aktywne_zadanie.cancel()` na korutynie `asyncio.Task` realizującej generację LLM/TTS i czysto wyłapuje `asyncio.CancelledError` (`with suppress(asyncio.CancelledError): await aktywne_zadanie`), co zamyka strumień i zatrzymuje naliczanie niepotrzebnych tokenów.
2. Serwer odsyła klientowi `{"type": "audio_stopped", "reason": "barge_in"}`, co natychmiast opróżnia bufor odtwarzania głośnika po stronie przeglądarki/telefonu.
3. **Co z historią rozmowy po przerwaniu?** Ważny detal produkcyjny: jeśli bot zdążył wypowiedzieć tylko 1. z 3 wygenerowanych zdań, do historii rozmowy LLM powinieneś zapisać **wyłącznie tę część, którą użytkownik faktycznie usłyszał** (a nie całe 3 zdania z bufora!), inaczej bot będzie przekonany, że podał już klientowi termin doręczenia, choć przerwano mu w połowie!
4. **Wywołania narzędzi w głosie (*fillers*):** gdy agent głosowy wywołuje narzędzie ERP/CRM trwające 600–1200 ms, zawsze odtwarza natychmiast krótką frazę wypełniającą (*„Już sprawdzam status tego zamówienia...”*), aby uniknąć nienaturalnej martwej ciszy na linii.

## 3. Implementacja serwera FastAPI WebSocket z *barge-in*

Spójrz na kod serwera [voice_server.py](code/02-realtime-voice-ws/voice_server.py) i testy w [test_voice_server.py](code/02-realtime-voice-ws/test_voice_server.py) — zwróć uwagę na bezpieczne sprzątanie `aktywne_zadanie` zarówno przy nowej wypowiedzi (`user_utterance`), przy przerwaniu (`barge_in`), jak i w bloku `except WebSocketDisconnect:` (ochrona przed wyciekiem zadań w tle po rozłączeniu klienta!):

```python
# plik: 02-realtime-voice-ws/voice_server.py
"""Realtime Voice Agent: buforowanie zdań pod streaming TTS i FastAPI WebSocket z barge-in."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import suppress

from fastapi import FastAPI, WebSocket, WebSocketDisconnect

app = FastAPI(title="Realtime Voice Agent (WebSocket + Barge-in)")


async def buforuj_zdania(strumien_tokenow: AsyncIterator[str]) -> AsyncIterator[str]:
    """Grupuje tokeny LLM w pełne zdania, aby TTS mógł zacząć mówić po < 500 ms."""
    bufor = ""
    async for token in strumien_tokenow:
        bufor += token
        while True:
            indeksy = [bufor.find(znak) for znak in (".", "?", "!") if znak in bufor]
            if not indeksy:
                break
            koniec = min(indeksy)
            zdanie = bufor[: koniec + 1].strip()
            bufor = bufor[koniec + 1 :]
            if zdanie:
                yield zdanie
    reszta = bufor.strip()
    if reszta:
        yield reszta


async def _strumien_odpowiedzi_tts(
    ws: WebSocket,
    zdania: list[str],
    opoznienie_klatki_s: float = 0.03,
) -> None:
    """Wysyła kolejne zdania (klatki TTS) na WebSocket; przerywa natychmiast przy CancelledError."""
    for indeks, zdanie in enumerate(zdania, start=1):
        await asyncio.sleep(opoznienie_klatki_s)
        await ws.send_json({"type": "tts_chunk", "seq": indeks, "text": zdanie})
    await ws.send_json({"type": "tts_done"})


@app.websocket("/ws/voice")
async def voice_endpoint(ws: WebSocket) -> None:
    """Obsługuje dwukierunkowy kanał głosowy z natychmiastowym przerywaniem (barge-in)."""
    await ws.accept()
    aktywne_zadanie: asyncio.Task[None] | None = None

    try:
        while True:
            zdarzenie = await ws.receive_json()
            typ = zdarzenie.get("type")

            if typ == "user_utterance":
                # Nowa wypowiedź anuluje ewentualną poprzednią odpowiedź bota
                if aktywne_zadanie is not None and not aktywne_zadanie.done():
                    aktywne_zadanie.cancel()
                    with suppress(asyncio.CancelledError):
                        await aktywne_zadanie

                zdania = [
                    "Sprawdzam status twojego zamówienia.",
                    "Paczka została nadana dziś rano.",
                    "Kurier doręczy ją jutro do południa.",
                ]
                aktywne_zadanie = asyncio.create_task(_strumien_odpowiedzi_tts(ws, zdania))

            elif typ == "barge_in":
                # Użytkownik wszedł w słowo (VAD) -> natychmiast zatrzymaj generację i TTS!
                przerwano = False
                if aktywne_zadanie is not None and not aktywne_zadanie.done():
                    aktywne_zadanie.cancel()
                    with suppress(asyncio.CancelledError):
                        await aktywne_zadanie
                    przerwano = True
                await ws.send_json(
                    {"type": "audio_stopped", "reason": "barge_in", "was_active": przerwano}
                )
    except WebSocketDisconnect:
        if aktywne_zadanie is not None and not aktywne_zadanie.done():
            aktywne_zadanie.cancel()
```

```python
# plik: 02-realtime-voice-ws/test_voice_server.py
"""Testy buforowania zdań TTS oraz serwera FastAPI WebSocket z obsługą barge-in."""

from __future__ import annotations

from collections.abc import AsyncIterator

from fastapi.testclient import TestClient

from voice_server import app, buforuj_zdania


async def _mock_tokeny() -> AsyncIterator[str]:
    for tok in ["Dzień ", "dobry", ". ", "W czym ", "pomóc", "? ", "Słucham"]:
        yield tok


async def test_buforowanie_zdan_emituje_zdania_przed_koncem_strumienia() -> None:
    zdania = [z async for z in buforuj_zdania(_mock_tokeny())]
    assert zdania == ["Dzień dobry.", "W czym pomóc?", "Słucham"]


def test_websocket_barge_in_natychmiast_przerywa_odtwarzanie_tts() -> None:
    klient = TestClient(app)
    with klient.websocket_connect("/ws/voice") as ws:
        ws.send_json({"type": "user_utterance", "text": "Gdzie jest moja paczka?"})

        # Odbieramy pierwsze zdanie z TTS, po czym użytkownik przerywa wypowiedź bota (barge-in)
        pierwszy = ws.receive_json()
        assert pierwszy["type"] == "tts_chunk"
        assert pierwszy["seq"] == 1

        ws.send_json({"type": "barge_in"})
        odp = ws.receive_json()
        assert odp["type"] == "audio_stopped"
        assert odp["reason"] == "barge_in"
        assert odp["was_active"] is True
```

### Co potwierdzają oba testy

- `test_buforowanie_zdan_emituje_zdania_przed_koncem_strumienia` dowodzi, że strumień 7 fragmentów tokenów zostaje poprawnie rozbity na 3 kompletne zdania (`"Dzień dobry."`, `"W czym pomóc?"`, `"Słucham"`), gotowe do natychmiastowego wysłania do TTS.
- `test_websocket_barge_in_natychmiast_przerywa_odtwarzanie_tts` otwiera prawdziwe połączenie WebSocket w `TestClient`, odbiera tylko 1. zdanie (`seq == 1`), wysyła `barge_in` i potwierdza natychmiastowe anulowanie aktywnej korutyny (`was_active is True`, bez emitowania zdań 2 i 3).

> **[TODO: LIVE-API]** (`API-14-02` w [TODO_LIVE_API.md](../TODO_LIVE_API.md)): W Fazie 2 podepniemy realną sesję audio pod OpenAI Realtime API lub Gemini Multimodal Live API i zmierzymy rzeczywiste opóźnienie *voice-to-voice* oraz czas zatrzymania przy *barge-in*.

## Ćwiczenia

1. **Pułapka skrótów w `buforuj_zdania`:** Co się stanie, jeśli LLM wygeneruje zdanie `"Koszt wynosi ok. 50 zł."` albo `"Spotkanie o godz. 14.30."`? Nasz prosty separator kropki przetnie je po `"ok."`! Zaproponuj konkretną poprawkę odporną na polskie skróty i liczby dziesiętne.
2. **Wybór architektury (Kaskada vs Realtime API):** Klient z branży medycznej potrzebuje rejestracji telefonicznej pacjentów po polsku z pełnym zapisem transkrypcji, maskowaniem PESEL przed LLM i kosztem poniżej \$0,07/min. Którą architekturę wybierzesz i dlaczego?
3. **Fałszywy *barge-in* przez echo głośnika:** Podczas testów aplikacji przeglądarkowej zauważasz, że bot przerywa sam sobie po 1 sekundzie od rozpoczęcia mówienia. Podaj przyczynę i dwa sposoby jej usunięcia.

<details><summary>Rozwiązania referencyjne</summary>

1. **Odporność na skróty i liczby w `buforuj_zdania`:** Przed cięciem na kropce sprawdzasz dwa warunki: (a) po kropce musi występować spacja lub koniec tekstu (chroni przed liczbami typu `14.30` i `99.50`!), oraz (b) słowo tuż przed kropką nie należy do listy polskich skrótów `("ok", "np", "dr", "ul", "tel", "godz", "tys", "mln")` (case-insensitive).
2. **Dobór architektury dla medycyny:** Wybierasz **architekturę kaskadową** (Silero VAD → streaming STT → `PIIVault` → szybki LLM → streaming polski TTS): daje pełną kontrolę nad polską fonetyką, pozwala deterministycznie zamaskować PESEL zanim trafi do modelu, zapisuje audytowalną transkrypcję tekstową i mieści się w budżecie < \$0,07/min.
3. **Pętla echa akustycznego (*self-barge-in*):** Mikrofon użytkownika zbiera głos samego bota płynący z głośnika i wyzwala detektor VAD, wysyłając fałszywy `barge_in`. Rozwiązania: (1) użycie transportu **WebRTC** z włączonym sprzętowym tłumieniem echa (**AEC**, `echoCancellation: true` w `getUserMedia`), oraz (2) ustawienie minimalnego progu trwania mowy użytkownika (np. 200–300 ms ciągłej aktywności VAD albo potwierdzenie ≥ 1 słowa przez STT) zamiast reagowania na pojedynczy trzask.

</details>

## Ściągawka

| Wymaganie | Kaskada (VAD+STT+LLM+TTS) | Native Speech-to-Speech |
| :--- | :--- | :--- |
| Latencja voice-to-voice | ~650–800 ms | ~300–450 ms |
| Kontrola PII / RBAC / audyt | Bardzo wysoka (tekst w środku) | Ograniczona (surowe audio) |
| Koszt za minutę | Niski (~ \$0,04–\$0,08/min) | Wyższy (~ \$0,15–\$0,30/min) |
| Transport dla przeglądarek / mobile | **WebRTC** (LiveKit Agents / Pipecat, UDP + AEC) | **WebRTC** / WebSocket (mostek SIP) |
| Naturalność emocji i intonacji | Średnia | Bardzo wysoka |

## Podsumowanie

1. Aby utrzymać naturalny rytm rozmowy telefonicznej (**< 800 ms**), każde ogniwo kaskady musi strumieniować równolegle — a `buforuj_zdania` uruchamia syntezę TTS już po pierwszym krótkim zdaniu LLM.
2. Dwukierunkowy kanał z natychmiastowym anulowaniem `asyncio.Task` realizuje niezawodny **barge-in** (< 150 ms), pod warunkiem czystego sprzątania zadań przy rozłączeniu oraz przycinania historii rozmowy do faktycznie odsłuchanego tekstu.
3. W produkcyjnych aplikacjach przeglądarkowych i mobilnych WebSocket zastępujemy **WebRTC** (`LiveKit Agents` / `Pipecat`), zyskując odporność UDP na straty pakietów oraz tłumienie echa (AEC).

---

**Poprzednia lekcja:** [1. Vision API: ekstrakcja faktur, tokeny kafelkowania i sumy kontrolne](01-vision-ekstrakcja-faktur-i-budzet-tokenow-obrazu.md) · **Następna lekcja:** [3. Browser Use / Playwright MCP, Computer Use i Streaming UI Events (SSE / AG-UI)](03-browser-use-computer-use-i-streaming-ui-events.md) · [Spis treści modułu](README.md) · [Spis treści serii](../README.md)
