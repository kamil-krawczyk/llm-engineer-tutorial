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
