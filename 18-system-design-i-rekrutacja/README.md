# Moduł 18: LLM System Design i Rozmowy Rekrutacyjne (Mid / Senior)

Ostatni moduł zamyka całą ścieżkę od Pythona do roli **Mid → Senior LLM / AI Engineer**. Dostajesz gotową 45-minutową ramę prowadzenia rozmowy *LLM System Design*, **4 pełne case studies z liczbami, schematami i kompromisami ADR**, zweryfikowane kalkulatory przepustowości/FinOps/GPU/Voice w Pythonie oraz przewodnik po najczęstszych pułapkach rekrutacyjnych.

## Spis lekcji

1. [01. Rama LLM System Design i 4 pełne case studies z kalkulatorami](01-rama-system-design-i-4-case-studies.md)
2. [02. Najczęstsze pytania techniczne, pułapki rekrutacyjne i obrona portfolio](02-pytania-rekrutacyjne-pulapki-i-obrona-portfolio.md)

## Tabela pokrycia planu

| Punkt planu (Moduł 18) | Lekcja i sekcja |
| :--- | :--- |
| Rama odpowiedzi na LLM System Design (SLO, budżet, dobór wzorca, evals i bezpieczeństwo od dnia 1.) | [Lekcja 1, sekcja 1](01-rama-system-design-i-4-case-studies.md#1-45-minutowa-rama-odpowiedzi-na-llm-system-design) |
| 4 pełne case studies (100k zgłoszeń FinOps, 5k RBAC RAG, Agent MCP+sandbox+HITL, Voice < 800 ms) | [Lekcja 1, sekcje 2–3](01-rama-system-design-i-4-case-studies.md#2-cztery-pełne-case-studies-z-liczbami-i-decyzjami-adr) |
| Kalkulatory przepustowości, latencji i TCO w Pythonie z testami jednostkowymi | [Lekcja 1, sekcja 3](01-rama-system-design-i-4-case-studies.md#3-kalkulatory-back-of-the-envelope-w-pythonie) |
| Najczęstsze pytania techniczne, pułapki rekrutacyjne, **Applied AI Discovery (kiedy NIE używać LLM)** i obrona portfolio z Modułu 17 | [Lekcja 2, sekcje 1–3](02-pytania-rekrutacyjne-pulapki-i-obrona-portfolio.md#1-najczęstsze-pytania-mid--senior-i-pułapki-rekrutacyjne) |

## Kod i weryfikacja

- [code/01-kalkulatory-system-design/](code/01-kalkulatory-system-design/) — kalkulatory QPS/FinOps (100k zgłoszeń), pojemności GPU z redundancją N+1 i budżetu Voice SLO (`pytest`, `ruff`, `mypy --strict`, test mutacyjny — 100% na żywo).
- Dziennik weryfikacji: [weryfikacja/01-rama-system-design-i-4-case-studies.md](weryfikacja/01-rama-system-design-i-4-case-studies.md).

---

Poprzedni moduł: [Moduł 17: Projekt Flagowy — Enterprise AI Copilots Platform](../17-projekt-flagowy-enterprise-copilot/README.md) | [Spis treści](../README.md)
