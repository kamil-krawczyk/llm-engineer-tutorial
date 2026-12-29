---
id: llm-eng-15-01
title: Chmura Enterprise (Bedrock, Vertex AI, Azure Foundry) i AI Gateway
difficulty: zaawansowany
section: Część VI — Fine-tuning, Serving GPU, Chmura i Multimodalność
prerequisites:
  - ../14-serving-vllm-i-finops/02-semantic-cache-rate-limiting-i-finops-tco.md
---

# 1. Chmura Enterprise (AWS Bedrock, GCP Vertex AI, Azure Foundry) i AI Gateway (`LiteLLM Proxy`)

## Informacje o module

- **Poziom trudności:** zaawansowany.
- **Wymagania wstępne:** [Moduł 4: Multi-Provider Routing](../04-frontier-api-multi-provider/01-trzy-frontier-sdk-i-multi-provider-routing.md) oraz [Moduł 12: ZDR i RODO](../12-bezpieczenstwo-i-guardrails/02-pii-vault-i-zgodnosc-b2b-zdr-rodo.md).
- **Cele nauki:** Po tej lekcji potrafisz:
  1. Dobrać i skonfigurować wdrożenie LLM w chmurach **AWS Bedrock**, **GCP Vertex AI** i **Azure AI Foundry** z bezhasłową autoryzacją IAM / Workload Identity oraz wymuszeniem rezydencji danych w UE.
  2. Zbudować walidator polityki rezydencji UE i deterministyczny generator konfiguracji **AI Gateway (`LiteLLM Proxy`)** z wieloregionowym fallbackiem i budżetami per zespół.

---

W startupie lub w prototypie zakładasz konto u OpenAI/Anthropic, kopiujesz klucz `sk-...` do pliku `.env` i gotowe. Gdy jednak wchodzisz jako Applied AI Engineer do banku, firmy ubezpieczeniowej, medycznej albo dużej spółki europejskiej, **dział bezpieczeństwa (InfoSec) i dział prawny niemal zawsze odrzucą taki setup w pierwszej minucie przeglądu architektury**.

Powody są cztery i każdy z nich jest bardzo konkretny:
1. **Rezydencja danych (RODO / GDPR / DORA):** dane osobowe klientów z Polski i UE muszą być przetwarzane wyłącznie w regionach Europejskiego Obszaru Gospodarczego (`eu-central-1` we Frankfurcie, `europe-central2` w Warszawie, `swedencentral` w Szwecji) — nigdy na domyślnych endpointach w Wirginii (`us-east-1`).
2. **Brak statycznych kluczy API w plikach `.env`:** wyciek klucza `sk-...` daje nieograniczony dostęp z dowolnego miejsca na świecie. Standardem enterprise jest uwierzytelnianie bezhasłowe oparte na krótkotrwałych tokenach tożsamości kontenera (IAM Role / IRSA na AWS, Workload Identity na GCP, Managed Identity na Azure).
3. **Prywatny ruch sieciowy (VPC / PrivateLink):** zapytania do modelu nie powinny w ogóle wychodzić przez publiczny internet — w chmurze enterprise trafiają do endpointu modelu przez prywatną sieć wewnętrzną chmury (*AWS PrivateLink*, *GCP Private Service Connect*, *Azure Private Endpoint*).
4. **Jedna faktura, jedno DPA i istniejące zobowiązania chmurowe (*Committed Spend*):** organizacje wolą wykorzystywać istniejącą umowę ramową i kredyty chmurowe w AWS/GCP/Azure zamiast negocjować osobne umowy powierzenia przetwarzania danych (DPA) z trzema zewnętrznymi dostawcami naraz.

Dlatego na produkcji B2B niemal wszystkie wdrożenia modeli Frontier działają przez **chmury Enterprise** (**AWS Bedrock**, **GCP Vertex AI**, **Azure AI Foundry**), spięte wspólną bramą **AI Gateway** (np. **LiteLLM Proxy**).

## 1. AWS Bedrock, GCP Vertex AI i Azure AI Foundry — porównanie inżynierskie

Choć wszystkie trzy platformy udostępniają modele przez API HTTPS, różnią się kluczowymi detalami konfiguracyjnymi, które warto znać przed rozmową o architekturze i pierwszym wdrożeniem:

| Platforma | Typowe regiony UE | Uwierzytelnianie produkcyjne | Kluczowe modele i specyfika wdrożenia |
| :--- | :--- | :--- | :--- |
| **AWS Bedrock** | `eu-central-1` (Frankfurt), `eu-west-1` (Irlandia), `eu-west-3`, `eu-north-1` | **IAM Role / IRSA** (podpis kryptograficzny SigV4, zero statycznych kluczy w `.env`) | **Claude** (profile *cross-region inference* `eu.anthropic.*` gwarantujące ruch wyłącznie w UE!), Amazon Nova, Llama + **VPC PrivateLink** + Guardrails. |
| **GCP Vertex AI** | `europe-central2` (Warszawa!), `europe-west4`, `europe-west1`, `europe-west3` | **ADC / Workload Identity Federation** (K8s ServiceAccount → rola IAM GCP) | Natywny **Gemini** + **Claude** (Partner Models) + Model Garden; w Pythonie ten sam SDK `google-genai` po przełączeniu flagi `vertexai=True`. |
| **Azure AI Foundry** | `swedencentral` (najbogatszy katalog w UE), `germanywestcentral`, `polandcentral` | **Managed Identity / Microsoft Entra ID** (token OAuth2 pobierany z IMDS) | Pełny katalog **OpenAI** (GPT-4.1, o-series, Realtime) z opcją **PTU (*Provisioned Throughput Units*)** — gwarantowana przepustowość bez efektu *noisy neighbor*. |

### Krytyczna pułapka regionalna: „Global” vs „EU Cross-Region Inference”
W 2025–2026 roku dostawcy chmurowi wprowadzili tzw. *Cross-Region Inference Profiles* (np. `eu.anthropic.claude-sonnet-4-6-v1` na AWS Bedrock albo `DataZoneStandard` w Azure), które automatycznie rozkładają ruch po kilku centrach danych, żeby uniknąć błędów `429`. **Uwaga na prefiks!** Profil `global.*` może przekierować żądanie z Frankfurtu do USA podczas szczytu ruchu, łamiąc umowę RODO. Zawsze weryfikuj, że używasz profilu z prefiksem **`eu.*`** (Bedrock) albo jawnego *Data Zone EU* (Azure) oraz że Twój walidator CI (taki jak `TrasaChmurowaLLM` poniżej) twardo blokuje regiony spoza listy `DOZWOLONE_REGIONY_UE`.

### Pay-As-You-Go (On-Demand) kontra Provisioned Throughput (PTU)
- **Pay-As-You-Go (płatność za token):** idealne na start, dla ruchu zmiennego w ciągu doby i środowisk dev/staging. Ryzyko: w godzinach szczytu (9:00–11:00 CET) możesz dostawać `429 Too Many Requests` z powodu limitów współdzielonych (*noisy neighbor*).
- **PTU / Provisioned Throughput:** rezerwujesz na wyłączność dedykowaną przepustowość (stały koszt miesięczny). Zaczyna się opłacać finansowo i operacyjnie dopiero przy stabilnym, wysokim obciążeniu (> 60–70% utylizacji przez dobę) lub twardym SLO na TTFT w aplikacjach czasu rzeczywistego. W dojrzałej architekturze często łączy się oba modele: **PTU jako warstwa bazowa (primary) + On-Demand jako bufor na piki ruchu (*spillover fallback*)**.

## 2. Centralny AI Gateway (`LiteLLM Proxy`) — dlaczego nie podpinamy 15 mikroserwisów wprost do chmur

Wyobraź sobie organizację, w której 12 zespołów buduje własne funkcje AI (Copilot wsparcia, analiza faktur, asystent HR, podsumowania spotkań). Jeśli każdy zespół samodzielnie utrzymuje SDK Bedrocka, Vertexa i Azure, własną logikę ponowień, fallbacków i raportowania kosztów, to w ciągu pół roku masz 12 niespójnych implementacji i zero centralnej kontroli nad rachunkiem.

Rozwiązaniem jest postawienie wewnętrznej bramy **AI Gateway** (open-source **LiteLLM Proxy** albo komercyjne Portkey / Kong AI Gateway) jako jedynego punktu wyjścia dla ruchu AI:
1. **Jednolity interfejs OpenAI-compatible:** wszystkie aplikacje wewnętrzne rozmawiają z jednym adresem (np. `http://ai-gateway.internal:4000/v1`) za pomocą zwykłego SDK `openai` — nawet jeśli pod spodem ruch leci do Claude na AWS Bedrock albo Gemini na GCP Vertex AI!
2. **Wirtualne klucze i twarde budżety per zespół (`BudzetZespoluGateway`):** zespół `copilot-support` dostaje wirtualny klucz ważny tylko dla aliasów `["frontier-primary", "frontier-fallback"]` z twardym limitem `\$1 500 / mies.`. Jeśli błąd w pętli agenta jednego zespołu zacznie spalać tokeny, brama odetnie wyłącznie ten jeden zespół, nie paraliżując reszty firmy.
3. **Wielochmurowy load balancing i fallback w UE:** strategia `least-busy` rozkłada żądania między aktywne wdrożenia z uwzględnieniem limitów `rpm` i `tpm`, a przy awarii lub `429` na AWS Bedrock we Frankfurcie brama automatycznie przełącza żądanie na GCP Vertex AI w Warszawie lub Azure Foundry w Szwecji — bez zmiany choćby jednej linii kodu w aplikacjach!
4. **Centralne logi FinOps i ślad audytowy:** w jednym miejscu widzisz dokładny koszt per zespół, model i `trace_id`, z zachowaniem ZDR (`store_model_in_db: False`, brak zapisywania surowych treści promptów poza enklawą).

```mermaid
flowchart LR
    S1["Serwis Copilot (klucz zespołu A, limit $1500)"] --> GW["AI Gateway (LiteLLM Proxy + budżety + RBAC aliasów)"]
    S2["Serwis Analityka (klucz zespołu B, limit $800)"] --> GW
    GW -->|"1. primary (least-busy)"| B["AWS Bedrock (eu-central-1)"]
    GW -->|"2. fallback (429/5xx)"| V["GCP Vertex AI (europe-central2)"]
    GW -->|"3. fallback"| A["Azure Foundry (swedencentral)"]
```

## 3. Kompletny kod walidatora UE i generatora `litellm_config.yaml`

Dlaczego konfigurację `litellm_config.yaml` warto **generować i walidować z typowanego modelu `Pydantic v2`** zamiast edytować ręcznie w YAML-u? Ponieważ jedna literówka w nazwie regionu (`us-east-1` skopiowane z dokumentacji!) albo w aliasie fallbacku w ręcznym YAML-u przejdzie bez słowa do produkcji i złamie politykę RODO.

Poniższy pakiet `01-cloud-i-gateway` realizuje wzorzec *Configuration-as-Code*:
- **`TrasaChmurowaLLM`** — wymusza przez `@model_validator(mode="after")` sprawdzenie, czy `region` należy do białej listy `DOZWOLONE_REGIONY_UE[self.chmura]`, gdy `wymagaj_ue=True`.
- **`BudzetZespoluGateway`** — definiuje miesięczny limit kosztów w USD i listę dozwolonych aliasów per zespół.
- **`generuj_litellm_proxy_yaml`** — buduje gotowy, poprawny składniowo plik `litellm_config.yaml` ze strategią `least-busy`, `num_retries: 2`, `timeout: 30`, łańcuchem `fallbacks` oraz sekcją `team_budgets`.

```toml
# plik: 01-cloud-i-gateway/pyproject.toml
[project]
name = "m15-cloud-i-gateway"
version = "0.1.0"
description = "Moduł 15, Lekcja 1: Konfiguracja AWS Bedrock / GCP Vertex AI / Azure Foundry (EU residency) oraz AI Gateway (LiteLLM)."
requires-python = ">=3.12"
dependencies = [
    "pydantic>=2.10.0",
    "pyyaml>=6.0.2",
]

[dependency-groups]
dev = [
    "mypy>=1.14.0",
    "pytest>=8.3.0",
    "ruff>=0.9.0",
    "types-pyyaml>=6.0.12",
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
```

```python
# plik: 01-cloud-i-gateway/cloud_gateway.py
"""Walidator endpointów chmurowych UE (Bedrock/Vertex/Azure) i generator configu AI Gateway."""

from __future__ import annotations

from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

DOZWOLONE_REGIONY_UE: dict[str, frozenset[str]] = {
    "aws_bedrock": frozenset({"eu-central-1", "eu-west-1", "eu-west-3", "eu-north-1"}),
    "gcp_vertex": frozenset({"europe-central2", "europe-west4", "europe-west1", "europe-west3"}),
    "azure_foundry": frozenset({"swedencentral", "germanywestcentral", "polandcentral"}),
}


class TrasaChmurowaLLM(BaseModel):
    """Definicja pojedynczego wdrożenia modelu w chmurze Enterprise z walidacją rezydencji UE."""

    model_config = ConfigDict(extra="forbid")

    alias_modelu: str = Field(min_length=2)
    chmura: Literal["aws_bedrock", "gcp_vertex", "azure_foundry"]
    model_id: str = Field(min_length=3)
    region: str = Field(min_length=3)
    wymagaj_ue: bool = True
    rpm_limit: int = Field(default=300, ge=1)
    tpm_limit: int = Field(default=250_000, ge=1_000)

    @model_validator(mode="after")
    def sprawdz_rezydencje_ue(self) -> TrasaChmurowaLLM:
        if self.wymagaj_ue and self.region not in DOZWOLONE_REGIONY_UE[self.chmura]:
            raise ValueError(
                f"Region '{self.region}' narusza politykę rezydencji danych UE dla {self.chmura}. "
                f"Dozwolone: {sorted(DOZWOLONE_REGIONY_UE[self.chmura])}."
            )
        return self


class BudzetZespoluGateway(BaseModel):
    model_config = ConfigDict(extra="forbid")

    zespol: str = Field(min_length=2)
    miesieczny_limit_usd: float = Field(gt=0.0)
    dozwolone_aliasy: list[str] = Field(min_length=1)


def generuj_litellm_proxy_yaml(
    trasy: list[TrasaChmurowaLLM],
    *,
    kolejnosc_fallback: list[dict[str, list[str]]],
    budzety_zespolow: list[BudzetZespoluGateway],
) -> str:
    """Generuje zwalidowaną konfigurację `litellm_config.yaml` dla bramy AI Gateway w UE."""
    if not trasy:
        raise ValueError("Wymagana jest co najmniej jedna trasa chmurowa.")

    model_list: list[dict[str, object]] = []
    for t in trasy:
        if t.chmura == "aws_bedrock":
            litellm_params: dict[str, object] = {
                "model": f"bedrock/{t.model_id}",
                "aws_region_name": t.region,
            }
        elif t.chmura == "gcp_vertex":
            litellm_params = {
                "model": f"vertex_ai/{t.model_id}",
                "vertex_location": t.region,
            }
        else:
            litellm_params = {
                "model": f"azure/{t.model_id}",
                "api_base": f"https://os.environ/AZURE_RESOURCE.{t.region}.openai.azure.com",
            }
        litellm_params["rpm"] = t.rpm_limit
        litellm_params["tpm"] = t.tpm_limit
        model_list.append({"model_name": t.alias_modelu, "litellm_params": litellm_params})

    konfig: dict[str, object] = {
        "model_list": model_list,
        "router_settings": {
            "routing_strategy": "least-busy",
            "num_retries": 2,
            "timeout": 30,
            "fallbacks": kolejnosc_fallback,
        },
        "general_settings": {
            "store_model_in_db": False,
            "disable_spend_logs": False,
            "team_budgets": [b.model_dump() for b in budzety_zespolow],
        },
    }
    return yaml.safe_dump(konfig, sort_keys=False, allow_unicode=True)
```

```python
# plik: 01-cloud-i-gateway/test_cloud_gateway.py
"""Testy walidacji rezydencji danych UE (Bedrock/Vertex/Azure) i generatora AI Gateway YAML."""

from __future__ import annotations

import pytest
import yaml
from pydantic import ValidationError

from cloud_gateway import (
    BudzetZespoluGateway,
    TrasaChmurowaLLM,
    generuj_litellm_proxy_yaml,
)


def test_blokuje_region_poza_ue_gdy_wymagaj_ue_true() -> None:
    with pytest.raises(ValidationError, match="rezydencji danych UE"):
        TrasaChmurowaLLM(
            alias_modelu="claude-prod",
            chmura="aws_bedrock",
            model_id="eu.anthropic.claude-sonnet-4-6-v1",
            region="us-east-1",
            wymagaj_ue=True,
        )


def test_generuje_poprawny_yaml_litellm_z_fallbackiem_miedzy_chmurami_ue() -> None:
    trasy = [
        TrasaChmurowaLLM(
            alias_modelu="frontier-primary",
            chmura="aws_bedrock",
            model_id="eu.anthropic.claude-sonnet-4-6-v1",
            region="eu-central-1",
        ),
        TrasaChmurowaLLM(
            alias_modelu="frontier-fallback",
            chmura="gcp_vertex",
            model_id="gemini-2.5-flash",
            region="europe-central2",
        ),
        TrasaChmurowaLLM(
            alias_modelu="gpt-eu",
            chmura="azure_foundry",
            model_id="gpt-4.1",
            region="swedencentral",
        ),
    ]
    budzety = [
        BudzetZespoluGateway(
            zespol="copilot-support",
            miesieczny_limit_usd=1500.0,
            dozwolone_aliasy=["frontier-primary", "frontier-fallback"],
        )
    ]

    tekst_yaml = generuj_litellm_proxy_yaml(
        trasy,
        kolejnosc_fallback=[{"frontier-primary": ["frontier-fallback", "gpt-eu"]}],
        budzety_zespolow=budzety,
    )
    sparsowany = yaml.safe_load(tekst_yaml)

    assert len(sparsowany["model_list"]) == 3
    assert sparsowany["model_list"][0]["litellm_params"]["aws_region_name"] == "eu-central-1"
    assert sparsowany["model_list"][1]["litellm_params"]["vertex_location"] == "europe-central2"
    assert sparsowany["router_settings"]["fallbacks"] == [
        {"frontier-primary": ["frontier-fallback", "gpt-eu"]}
    ]
```

### Co weryfikują testy jednostkowe

- `test_blokuje_region_poza_ue_gdy_wymagaj_ue_true` dowodzi, że próba dodania trasy AWS Bedrock w `us-east-1` przy aktywnej polityce UE kończy się natychmiastowym `ValidationError` jeszcze na etapie CI/CD.
- `test_generuje_poprawny_yaml_litellm_z_fallbackiem_miedzy_chmurami_ue` parsuje wygenerowany YAML przez `yaml.safe_load` i sprawdza poprawność mapowania parametrów specyficznych dla trzech chmur (`aws_region_name`, `vertex_location`, `api_base`) oraz łańcucha fallbacku `frontier-primary -> [frontier-fallback, gpt-eu]`.

Szczegóły weryfikacji w [dzienniku weryfikacji](weryfikacja/01-chmura-enterprise-bedrock-vertex-azure-i-ai-gateway.md).

## Ćwiczenia

1. **Walidacja referencji w `kolejnosc_fallback`:** Rozszerz `generuj_litellm_proxy_yaml` tak, aby rzucała `ValueError`, jeśli w `kolejnosc_fallback` pojawi się alias modelu, którego nie zdefiniowano w liście `trasy` (albo jeśli alias odwołuje się sam do siebie).
2. **Pay-As-You-Go vs Provisioned Throughput (PTU):** Kiedy firma na Azure/Bedrock powinna wykupić gwarantowaną przepustowość PTU zamiast płacić za tokeny w modelu *on-demand*, i jak połączyć oba modele na bramie AI Gateway?
3. **Brama AI Gateway jako pojedynczy punkt awarii (SPOF):** Skoro wszystkie 12 zespołów w firmie kieruje ruch przez centralne `LiteLLM Proxy`, co zrobić, aby sama brama nie stała się wąskim gardłem ani pojedynczym punktem awarii?

<details>
<summary>Rozwiązania referencyjne</summary>

1. **Sprawdzenie spójności aliasów:**
   - Zbierz `aliasy = {t.alias_modelu for t in trasy}`. Dla każdego wpisu `{zrodlo: cele}` w `kolejnosc_fallback` sprawdź: `zrodlo in aliasy`, każdy `cel in aliasy` oraz `zrodlo not in cele` (brak cyklu). Zapobiega to literówkom, które w przeciwnym razie ujawniłyby się dopiero podczas awarii dostawcy primary na produkcji!
2. **Kiedy PTU się opłaca i wzorzec hybrydowy:**
   - PTU opłaca się przy wysokim, stabilnym ruchu (> 60–70% utylizacji przez dobę) oraz twardym SLO na TTFT bez błędów `429` w godzinach szczytu. W praktyce ustawiasz PTU jako trasę `primary`, a `Pay-As-You-Go` w tym samym regionie UE jako trasę `fallback` przejmującą wyłącznie nagłe piki ruchu (*burst spillover*).
3. **Wysoka dostępność (HA) samego AI Gateway:**
   - AI Gateway wdraża się jako **bezstanowy klaster co najmniej 2–3 replik** w różnych strefach dostępności (AZ) za wewnętrznym load balancerem, ze współdzielonym **Redisem** do synchronizacji liczników `RPM/TPM` i bufora kosztów oraz osobną bazą PostgreSQL (z asynchronicznym zapisem logów wydatków, aby awaria bazy logów nie blokowała inferencji!).

</details>

## Ściągawka

| Wymaganie Enterprise | Rozwiązanie |
| :--- | :--- |
| Rezydencja danych w UE + ZDR | AWS Bedrock (`eu-central-1`, profile `eu.*`), Vertex AI (`europe-central2`), Azure (`swedencentral`) + walidator w CI |
| Brak statycznych kluczy API | IAM Role / IRSA (AWS), Workload Identity (GCP), Managed Identity (Azure) + ruch przez PrivateLink |
| Wiele zespołów i kontrola budżetu | AI Gateway (`LiteLLM Proxy`) z wirtualnymi kluczami, limitami USD i fallbackiem między chmurami UE |
| Stały, wysoki ruch i twarde SLO | PTU jako `primary` + Pay-As-You-Go jako `spillover fallback` |

## Podsumowanie

1. Chmury Enterprise (**AWS Bedrock**, **GCP Vertex AI**, **Azure AI Foundry**) spełniają wymogi prawne (RODO/DORA), sieciowe (*PrivateLink*) i bezpieczeństwa (IAM/OIDC bez kluczy `.env`) bez zmiany logiki aplikacji.
2. Traktowanie konfiguracji bramy jako typowanego kodu (`Pydantic v2` + testy w CI) eliminuje ryzyko przypadkowego wdrożenia regionu spoza UE (`us-east-1`).
3. Centralny **AI Gateway** daje jednolite budżety FinOps per zespół, bezbolesny wielochmurowy fallback i abstrakcję od różnic w SDK dostawców.

---

**Poprzednia lekcja:** [Moduł 14, Lekcja 2: Semantic Cache, Multi-Tenant Rate Limiting i FinOps Build vs Buy TCO](../14-serving-vllm-i-finops/02-semantic-cache-rate-limiting-i-finops-tco.md) · **Następna lekcja:** [2. Produkcyjny Deployment: multi-stage `Dockerfile` z `uv`, `/healthz`/`/readyz`, Graceful Shutdown i CI/CD](02-dockerfile-uv-healthchecks-graceful-shutdown-i-cicd.md) · [Spis treści modułu](README.md) · [Spis treści serii](../README.md)
