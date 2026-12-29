# Moduł 4: Modele Frontier (OpenAI, Anthropic Claude, Google Gemini) i Multi-Provider Routing

W tym module przechodzisz z lokalnych fundamentów Pythona do **produkcyjnej integracji ze wszystkimi trzema głównymi dostawcami modeli Frontier**: OpenAI (`openai`), Anthropic Claude (`anthropic`) oraz Google Gemini (`google-genai`). Zamiast przywiązywać całą architekturę aplikacji do jednego dostawcy i przepłacać za powtarzalny kontekst, budujesz czystą warstwę abstrakcji opartą na `Protocol`, deterministyczny router z polityką *fallback*, ochronę przed unieważnianiem **Prompt Caching** oraz generator zadań **Batch API**.

## Spis lekcji

1. [Trzy oficjalne SDK (`openai`, `anthropic`, `google-genai`) i Multi-Provider Routing](01-trzy-frontier-sdk-i-multi-provider-routing.md)
2. [Ekonomia tokenów w praktyce: Prompt Caching i Batch API](02-prompt-caching-i-batch-api.md)

## Tabela pokrycia planu

| Punkt planu (`PLAN_TUTORIALI_LLM_ENGINEER.md`) | Lekcja i sekcja |
| :--- | :--- |
| 4.1 Oficjalne SDK (`openai`, `anthropic`, `google-genai`) — mapowanie ról, parametrów, tokenów i błędów do jednego `Protocol` | [Lekcja 1 — sekcje 1 i 2](01-trzy-frontier-sdk-i-multi-provider-routing.md#1-dlaczego-nie-pisze-się-aplikacji-pod-jedno-sdk-i-różnice-protokołów) |
| 4.2 Multi-Provider Routing, polityki *fallback* (Claude → Gemini → OpenAI), porównanie z LiteLLM, śledzenie kosztów | [Lekcja 1 — sekcje 3 i 4](01-trzy-frontier-sdk-i-multi-provider-routing.md#3-multi-provider-routing-fallback-i-porównanie-z-litellm) |
| 4.3 Prompt Caching (Anthropic `cache_control`, OpenAI automatic, Gemini context caching — do 90% oszczędności) | [Lekcja 2 — sekcje 1 i 2](02-prompt-caching-i-batch-api.md#1-jak-działa-prompt-caching-pod-spodem-i-różnice-u-trzech-dostawców) |
| 4.3 Batch API (przetwarzanie asynchroniczne 50% taniej, generator i parser JSONL) | [Lekcja 2 — sekcje 3 i 4](02-prompt-caching-i-batch-api.md#3-batch-api-50-taniej-w-zamian-za-okno-24h) |

## Weryfikacja modułu (Faza 1 na żywo + Faza 2 `[TODO: LIVE-API]`)

```bash
cd llm-engineer-tutorial
nix-shell shell.nix --run '
  for d in 01-multi-provider 02-caching-i-batch; do
    (cd 04-frontier-api-multi-provider/code/$d && uv sync && uv run ruff check . && uv run mypy . && uv run pytest -v) || exit 1
  done
'
```

Dzienniki weryfikacji:
- [weryfikacja/01-trzy-frontier-sdk-i-multi-provider-routing.md](weryfikacja/01-trzy-frontier-sdk-i-multi-provider-routing.md)
- [weryfikacja/02-prompt-caching-i-batch-api.md](weryfikacja/02-prompt-caching-i-batch-api.md)

---

[← Moduł 3: Fundamenty LLM dla AI Engineera](../03-fundamenty-llm-dla-ai-engineera/README.md) | [Moduł 5: Context Engineering i Structured Outputs →](../05-context-engineering-i-structured-outputs/README.md) | [Spis treści kursu](../README.md)
