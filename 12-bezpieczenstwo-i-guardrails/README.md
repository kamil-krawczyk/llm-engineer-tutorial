# Moduł 12: Bezpieczeństwo LLM (OWASP Top 10), Guardrails i Zgodność Prawna

Ten moduł przygotowuje system AI na realne zagrożenia w środowisku korporacyjnym: ataki **Direct i Indirect Prompt Injection**, przejęcie narzędzi (*Excessive Agency*), wycieki promptu systemowego, wycieki danych osobowych (**PII Vault** z walidacją sum kontrolnych PESEL, NIP i Luhna) oraz wymagania techniczne **ZDR**, **RODO** i **EU AI Act**.

## Spis lekcji

1. [01. OWASP LLM Top 10, Prompt Injection i Defense in Depth](01-owasp-llm-prompt-injection-i-defense-in-depth.md)
2. [02. PII Redaction & Vault oraz ZDR, RODO i EU AI Act w B2B](02-pii-vault-i-zgodnosc-b2b-zdr-rodo.md)

## Tabela pokrycia planu

| Punkt planu (Moduł 12) | Lekcja i sekcja |
| :--- | :--- |
| OWASP Top 10 for LLM Applications: Direct & Indirect Prompt Injection, Excessive Agency, System Prompt Leakage | [Lekcja 1, sekcje 1–2](01-owasp-llm-prompt-injection-i-defense-in-depth.md#1-dlaczego-prompt-injection-nie-da-się-załatać-samym-promptem) |
| Obrona wielowarstwowa (*Defense in Depth*): *least privilege*, guardrails synchroniczne i *speculative guardrails* | [Lekcja 1, sekcje 2–3](01-owasp-llm-prompt-injection-i-defense-in-depth.md#2-obrona-wielowarstwowa-least-privilege-canary-i-speculative-guardrails) |
| PII Redaction & Vault (anonimizacja PESEL/NIP/e-mail/kart przed API i odtwarzanie w odpowiedzi) | [Lekcja 2, sekcje 1–2](02-pii-vault-i-zgodnosc-b2b-zdr-rodo.md#1-architektura-pii-redaction--vault-i-walka-z-fałszywymi-alarmami) |
| Prywatność i regulacje B2B: umowy Zero Data Retention (ZDR), rezydencja w UE, RODO i EU AI Act (mechanizmy techniczne) | [Lekcja 2, sekcja 3](02-pii-vault-i-zgodnosc-b2b-zdr-rodo.md#3-zdr-rezydencja-danych-w-ue-rodo-i-eu-ai-act-w-praktyce-inżynierskiej) |

## Kod i weryfikacja

- [code/01-owasp-i-guardrails/](code/01-owasp-i-guardrails/) — 14 testów red-teamingowych (normalizacja zero-width, Direct/Indirect Injection, izolacja XML, Least Privilege, Canary Token, `asyncio` Speculative Guardrail) + test mutacyjny.
- [code/02-pii-vault/](code/02-pii-vault/) — 8 testów sejfu `PIIVault` z sumami kontrolnymi PESEL, NIP i kart (Luhn) + test mutacyjny (łącznie **22 automatyczne testy bezpieczeństwa**).
- Dzienniki weryfikacji: [weryfikacja/01-owasp-llm-prompt-injection-i-defense-in-depth.md](weryfikacja/01-owasp-llm-prompt-injection-i-defense-in-depth.md), [weryfikacja/02-pii-vault-i-zgodnosc-b2b-zdr-rodo.md](weryfikacja/02-pii-vault-i-zgodnosc-b2b-zdr-rodo.md).

---

Poprzedni moduł: [Moduł 11: Obserwowalność i Evals](../11-evals-i-obserwowalnosc/README.md) | Następny moduł: [Moduł 13: Fine-tuning i Destylacja](../13-finetuning-destylacja-chmura/README.md) | [Spis treści](../README.md)
