# Moduł 3: Fundamenty LLM dla AI Engineera — jak działają modele pod spodem

Ten moduł buduje kompletny, samowystarczalny model mentalny działania dużych modeli językowych (LLM) **bez zakładania wcześniejszej znajomości uczenia maszynowego ani lektury serii `slm-tutorial`**. Zamiast akademickiej matematyki treningu sieci (pochodnych, *backpropagation*, optymalizatorów) skupiamy się na mechanizmach, które bezpośrednio sterują kosztami, latencją, niezawodnością i bezpieczeństwem systemów produkcyjnych: bezstanowości API, cyklu życia modeli, tokenizacji BPE, mechanizmie uwagi (*Self-Attention*) z GQA, buforze KV Cache, fazach *Prefill* i *Decode*, samplingu, maskowaniu logitów (*Constrained Decoding*), kwantyzacji oraz granicach determinizmu na GPU.

## Spis lekcji

1. [Czym jest LLM, jak powstaje, bezstanowość API i dlaczego modele halucynują](01-jak-powstaje-llm-bezstanowosc-i-halucynacje.md)
2. [Od tekstu do pamięci kontekstu: tokenizacja BPE, Attention/GQA, KV Cache i Prefill vs Decode](02-tokenizacja-attention-kv-cache-i-prefill-decode.md)
3. [Generowanie tekstu, sampling, maskowanie logitów, kwantyzacja i granice determinizmu](03-sampling-maskowanie-logitow-kwantyzacja-i-determinizm.md)

## Tabela pokrycia planu

| Punkt planu (`PLAN_TUTORIALI_LLM_ENGINEER.md`) | Lekcja i sekcja |
| :--- | :--- |
| 3.1 Architektura *decoder-only*, wagi jako stratna kompresja, *knowledge cutoff*, halucynacje, pamięć wag vs kontekst | [Lekcja 1 — sekcja 1](01-jak-powstaje-llm-bezstanowosc-i-halucynacje.md#1-llm-jako-system-probabilistyczny-stratna-kompresja-i-halucynacje) |
| 3.1 Cykl życia (*Pre-training* → *SFT* → *Alignment*), modele *base* / *instruct* / *reasoning*, *chat templates* i brak twardej bariery w prompcie systemowym | [Lekcja 1 — sekcja 2](01-jak-powstaje-llm-bezstanowosc-i-halucynacje.md#2-cykl-życia-modelu-szablon-czatu-i-dlaczego-prompt-systemowy-nie-jest-firewallem) |
| 3.1 Bezstanowość (*statelessness*) LLM, koszt kwadratowy historii oraz *Dense* vs *MoE* i czytanie benchmarków | [Lekcja 1 — sekcje 3 i 4](01-jak-powstaje-llm-bezstanowosc-i-halucynacje.md#3-bezstanowość-llm-i-kwadratowy-wzrost-kosztów-rozmowy) |
| 3.2 Tokenizacja BPE (ręczny `MiniBPE`), narzut języka polskiego i jego wpływ na rachunek API oraz embeddingi tokenów vs dokumentów | [Lekcja 2 — sekcje 1 i 2](02-tokenizacja-attention-kv-cache-i-prefill-decode.md#1-tokenizacja-bpe-dlaczego-llm-nie-widzi-liter-i-dlaczego-polski-kosztuje-więcej) |
| 3.2 Mechanizm uwagi (*Self-Attention*: `Q`, `K`, `V`), GQA, efekt *Lost in the Middle*, wzór na KV Cache oraz fazy *Prefill* (TTFT) vs *Decode* (ITL) | [Lekcja 2 — sekcje 3 i 4](02-tokenizacja-attention-kv-cache-i-prefill-decode.md#3-self-attention-gqa-i-skąd-bierze-się-efekt-lost-in-the-middle) |
| 3.3 Logity, `softmax`, `temperature`, `top_k` / `top_p` / `min_p`, kary za powtórzenia i maskowanie logitów (*Constrained Decoding*) | [Lekcja 3 — sekcje 1 i 2](03-sampling-maskowanie-logitow-kwantyzacja-i-determinizm.md#1-logity-softmax-i-filtry-samplingu) |
| 3.3 Dlaczego `temperature=0` nie daje 100% determinizmu (niełączność FP16, batching, MoE) oraz kwantyzacja (`FP16` / `FP8` / `INT4`) oczami AI Engineera | [Lekcja 3 — sekcje 3 i 4](03-sampling-maskowanie-logitow-kwantyzacja-i-determinizm.md#3-dlaczego-temperature0-nie-gwarantuje-100-determinizmu) |

## Weryfikacja modułu (100% na żywo)

```bash
cd llm-engineer-tutorial
nix-shell shell.nix --run '
  for d in 01-cykl-zycia-i-bezstanowosc 02-tokeny-attention-kv 03-sampling-i-kwantyzacja; do
    (cd 03-fundamenty-llm-dla-ai-engineera/code/$d && uv sync && uv run ruff check . && uv run mypy . && uv run pytest -v) || exit 1
  done
'
```

Dzienniki weryfikacji:
- [weryfikacja/01-jak-powstaje-llm-bezstanowosc-i-halucynacje.md](weryfikacja/01-jak-powstaje-llm-bezstanowosc-i-halucynacje.md)
- [weryfikacja/02-tokenizacja-attention-kv-cache-i-prefill-decode.md](weryfikacja/02-tokenizacja-attention-kv-cache-i-prefill-decode.md)
- [weryfikacja/03-sampling-maskowanie-logitow-kwantyzacja-i-determinizm.md](weryfikacja/03-sampling-maskowanie-logitow-kwantyzacja-i-determinizm.md)

---

[← Moduł 2: Asyncio, FastAPI i NumPy/Pandas](../02-python-async-fastapi-dane/README.md) | [Moduł 4: Frontier API i Multi-Provider Routing →](../04-frontier-api-multi-provider/README.md) | [Spis treści kursu](../README.md)
