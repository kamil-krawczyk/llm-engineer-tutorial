# Moduł 1: Python od zera dla programisty — model pamięci, idiomy, `typing`, `Pydantic v2`, `pytest`

Ten moduł nie uczy „co to jest pętla `for`” ani „jak działa instrukcja `if`”. Jest napisany z myślą o programiście znającym już Go, Dart lub inny język statycznie typowany, który potrzebuje **dokładnych, prawdziwych modeli mentalnych Pythona** pod produkcyjną inżynierię AI: jak działa pamięć obiektów i referencje w CPythonie, jak działają leniwe strumienie (`yield`), dekoratory, `Protocol` (odpowiednik interfejsów w Go), `Pydantic v2` oparty o Rust oraz profesjonalne testowanie w `pytest`.

## Spis lekcji

1. [Model pamięci CPythona, referencje, mutowalność i protokół `with`](01-model-pamieci-mutowalnosc-i-zasoby.md)
2. [Generatory (`yield`), dekoratory i system typów (`Protocol`, PEP 695, `slots`)](02-generatory-dekoratory-i-system-typow.md)
3. [`Pydantic v2` pod spodem (Rust, dyskryminowane unie, JSON Schema) i `pytest`](03-pydantic-v2-i-pytest.md)

## Tabela pokrycia planu

| Punkt planu (`PLAN_TUTORIALI_LLM_ENGINEER.md`) | Lekcja i sekcja |
| :--- | :--- |
| 1.1 Model obiektowy, referencje, mutowalność vs niemutowalność, pułapka `def f(x=[])`, kopiowanie płytkie vs głębokie | [Lekcja 1 — sekcje 1 i 2](01-model-pamieci-mutowalnosc-i-zasoby.md#1-zmienna-jako-etykieta-na-obiekt-i-pułapki-mutowalności) |
| 1.1 *Comprehensions*, `pathlib.Path`, protokół `with` (`__enter__`/`__exit__` zamiast `defer`), `try/except` i `raise ... from err` | [Lekcja 1 — sekcje 3 i 4](01-model-pamieci-mutowalnosc-i-zasoby.md#3-protokół-with-pathlibpath-i-łańcuchy-wyjątków) |
| 1.2 Argumenty nazwane, `*args`/`**kwargs`, generatory (`yield`, leniwy streaming w O(1) RAM) | [Lekcja 2 — sekcje 1 i 2](02-generatory-dekoratory-i-system-typow.md#1-generatory-yield-i-dlaczego-strumienie-llm-nie-trafiają-do-listy) |
| 1.2 Dekoratory (`functools.wraps`), `typing` (`Protocol`, `Literal`, `Annotated`, typy generyczne, `dataclass(frozen=True, slots=True)`) | [Lekcja 2 — sekcje 3 i 4](02-generatory-dekoratory-i-system-typow.md#3-dekoratory-funkcje-owijające-w-fastapi-pydanticai-i-langfuse) |
| 1.3 `Pydantic v2` (`pydantic-core` w Rust), `BaseModel`, `Field`, walidatory, dyskryminowane unie, `model_json_schema()`, `model_validate_json` | [Lekcja 3 — sekcje 1, 2 i 3](03-pydantic-v2-i-pytest.md#1-pydantic-v2-pod-spodem-dlaczego-walidacja-w-rust-rządzi-ai) |
| 1.4 Testowanie inżynierskie w `pytest` (`fixtures`, `parametrize`, `monkeypatch`, `pytest.raises`, test mutacyjny) + ćwiczenie praktyczne (parser konfiguracji + ekstraktor JSONL) | [Lekcja 3 — sekcje 4 i 5](03-pydantic-v2-i-pytest.md#4-testowanie-inżynierskie-w-pytest-i-test-mutacyjny) |

## Weryfikacja modułu (100% na żywo)

```bash
cd llm-engineer-tutorial
nix-shell shell.nix --run '
  for d in 01-model-pamieci 02-generatory-typy 03-pydantic-pytest; do
    (cd 01-python-podstawy-i-pydantic/code/$d && uv sync && uv run ruff check . && uv run mypy . && uv run pytest -v) || exit 1
  done
'
```

Dzienniki weryfikacji:
- [weryfikacja/01-model-pamieci-mutowalnosc-i-zasoby.md](weryfikacja/01-model-pamieci-mutowalnosc-i-zasoby.md)
- [weryfikacja/02-generatory-dekoratory-i-system-typow.md](weryfikacja/02-generatory-dekoratory-i-system-typow.md)
- [weryfikacja/03-pydantic-v2-i-pytest.md](weryfikacja/03-pydantic-v2-i-pytest.md)

---

[← Moduł 0: Środowisko i narzędzia](../00-srodowisko-i-narzedzia/README.md) | [Spis treści kursu](../README.md)
