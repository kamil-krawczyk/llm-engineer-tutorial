# Moduł 16: Multimodalność (Vision / Dokumenty) i Realtime Voice Agents

Ten moduł wprowadza dwa najszybciej rosnące obszary produkcyjnego AI: **ekstrakcję danych ze skanów i faktur (Vision API)** z twardą weryfikacją arytmetyczną w `Decimal`/`Pydantic v2` oraz **konwersacyjnych agentów głosowych czasu rzeczywistego** z budżetem latencji poniżej **800 ms** i natychmiastowym przerywaniem wypowiedzi (*barge-in*) na `FastAPI WebSocket`.

## Spis lekcji

1. [01. Vision API: ekstrakcja faktur, tokeny kafelkowania i sumy kontrolne](01-vision-ekstrakcja-faktur-i-budzet-tokenow-obrazu.md)
2. [02. Realtime Voice Agent: budżet latencji < 800 ms, WebSocket/WebRTC i barge-in](02-realtime-voice-agent-websocket-i-barge-in.md)
3. [03. Browser Use / Playwright MCP, Computer Use i Streaming UI Events (SSE / AG-UI)](03-browser-use-computer-use-i-streaming-ui-events.md)

## Tabela pokrycia planu

| Punkt planu (Moduł 16) | Lekcja i sekcja |
| :--- | :--- |
| Produkcyjne pipeline’y Vision: ekstrakcja faktur/tabel do `Pydantic v2`, koszt kafelkowania, sumy kontrolne | [Lekcja 1, sekcje 1–2](01-vision-ekstrakcja-faktur-i-budzet-tokenow-obrazu.md#1-jak-modele-vision-liczą-tokeny-obrazu-i-dlaczego-rozdzielczość-kosztuje) |
| Architektura Realtime Voice Agent: kaskada (VAD → STT → LLM → TTS) vs Speech-to-Speech (OpenAI Realtime / Gemini Live) | [Lekcja 2, sekcja 1](02-realtime-voice-agent-websocket-i-barge-in.md#1-kaskada-niskolatencyjna-kontra-natywne-speech-to-speech-api) |
| Budżet latencji (< 800 ms), buforowanie zdań, serwer FastAPI WebSocket, *barge-in* i WebRTC (LiveKit/Pipecat) | [Lekcja 2, sekcje 2–3](02-realtime-voice-agent-websocket-i-barge-in.md#2-budżet-latencji--800-ms-buforowanie-zdań-i-barge-in) |
| Browser Use (Playwright MCP / A11y Tree), Computer Use (VLM), guardrails DOM i Streaming UI Events (SSE / AG-UI) | [Lekcja 3, sekcje 1–3](03-browser-use-computer-use-i-streaming-ui-events.md#1-accessibility-tree-playwright-mcp-kontra-computer-use-zrzuty-ekranu-vlm) |

## Kod i weryfikacja

- [code/01-vision-faktury/](code/01-vision-faktury/) — kalkulator tokenów kafelkowania Vision oraz `FakturaVision` (`Pydantic v2` + `Decimal` sumy kontrolne) + test mutacyjny.
- [code/02-realtime-voice-ws/](code/02-realtime-voice-ws/) — buforowanie zdań `buforuj_zdania` oraz serwer `FastAPI` WebSocket (`/ws/voice`) z testem `barge_in` na żywo + test mutacyjny.
- [code/03-browser-i-ag-ui/](code/03-browser-i-ag-ui/) — sanityzacja drzewa A11y przeciw DOM Prompt Injection, bramka HITL dla akcji UI i serializacja zdarzeń SSE/AG-UI (`pytest`, `ruff`, `mypy --strict`).
- Dzienniki weryfikacji: [weryfikacja/01-vision-ekstrakcja-faktur-i-budzet-tokenow-obrazu.md](weryfikacja/01-vision-ekstrakcja-faktur-i-budzet-tokenow-obrazu.md), [weryfikacja/02-realtime-voice-agent-websocket-i-barge-in.md](weryfikacja/02-realtime-voice-agent-websocket-i-barge-in.md), [weryfikacja/03-browser-use-computer-use-i-streaming-ui-events.md](weryfikacja/03-browser-use-computer-use-i-streaming-ui-events.md).

---

Poprzedni moduł: [Moduł 15: Chmura Enterprise, AI Gateway i Deployment](../15-cloud-ai-gateway-i-deployment/README.md) | Następny moduł: [Moduł 17: Projekt Flagowy — Enterprise AI Copilots Platform](../17-projekt-flagowy-enterprise-copilot/README.md) | [Spis treści](../README.md)
