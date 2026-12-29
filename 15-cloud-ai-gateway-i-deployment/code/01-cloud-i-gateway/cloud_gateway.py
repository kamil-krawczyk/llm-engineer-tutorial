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
