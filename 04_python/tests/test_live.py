"""Testes contra a API real. Rodar com: RUN_LIVE=1 pytest -m live -s
Usam so leitura e o cenario de falha simulada, entao nao criam cupom nem aprovacao."""
import os

import httpx
import pytest

from config import settings
from tools import http as qc_http
from tools.delivery import get_delivery_status

pytestmark = [pytest.mark.live, pytest.mark.skipif(os.environ.get("RUN_LIVE") != "1", reason="defina RUN_LIVE=1")]


@pytest.fixture(autouse=True)
def api_real(api, monkeypatch):
    monkeypatch.setattr(qc_http, "BACKOFF", (1.0, 2.0))
    qc_http.set_transport(None)  # troca a API falsa pela real
    yield


def test_health():
    r = httpx.get(settings.api_base_url + "/health", timeout=10)
    assert r.status_code == 200 and r.json()["status"] == "ok"


def test_ids_do_seed():
    assert get_delivery_status(shipment_id="SHP-90045")["atraso_dias"] == 4
    assert get_delivery_status(shipment_id="SHP-90051")["status"] == "lost"
    assert get_delivery_status(order_id="ORD-2026-10001")["atraso_confirmado"] is False
    assert get_delivery_status(order_id="ORD-2026-10031")["error_code"] == "not_found"
    assert get_delivery_status(shipment_id="SHP-00000")["error_code"] == "not_found"


def test_lab_error_e_lab_slow(monkeypatch):
    monkeypatch.setattr(settings, "scenario", "server_error")
    assert get_delivery_status(shipment_id="SHP-90045")["error_code"] == "upstream_unavailable"
    monkeypatch.setattr(settings, "scenario", "slow")
    monkeypatch.setattr(settings, "api_retries", 0)
    assert get_delivery_status(shipment_id="SHP-90045")["error_code"] == "timeout"
