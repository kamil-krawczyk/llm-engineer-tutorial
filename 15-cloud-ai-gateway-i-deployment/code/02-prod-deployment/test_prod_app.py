# plik: 02-prod-deployment/test_prod_app.py
"""Testy sond Kubernetes (/healthz, /readyz), stanu draining i licznika aktywnych strumieni."""

from __future__ import annotations

from fastapi.testclient import TestClient

from prod_app import StanUslugiAI, utworz_serwis_produkcyjny


def test_healthz_i_readyz_w_stanie_normalnym_oraz_awarii_zaleznosci() -> None:
    stan = StanUslugiAI()
    app = utworz_serwis_produkcyjny(stan)

    with TestClient(app) as client:
        assert client.get("/healthz").status_code == 200
        odp_ready = client.get("/readyz")
        assert odp_ready.status_code == 200
        assert odp_ready.json()["status"] == "ready"

        # Symulacja utraty połączenia z Qdrant/Postgres -> /readyz = 503, ale /healthz = 200!
        stan.zaleznosci_ok = False
        assert client.get("/healthz").status_code == 200
        assert client.get("/readyz").status_code == 503


def test_draining_odrzuca_nowe_strumienie_i_zeruje_licznik_po_zakonczeniu() -> None:
    stan = StanUslugiAI()
    app = utworz_serwis_produkcyjny(stan)

    with TestClient(app) as client:
        odp = client.get("/v1/stream", params={"pytanie": "test"})
        assert odp.status_code == 200
        assert "[DONE]" in odp.text
        assert stan.aktywne_strumienie == 0

        stan.zamykanie = True
        assert client.get("/readyz").status_code == 503
        assert client.get("/v1/stream").status_code == 503
