"""API falsa em memoria, montada com respostas reais capturadas da API Quantum Commerce."""
import json
import re

import httpx
import pytest

from config import settings
from tools import http as qc_http

EVENTS = [{"timestamp": "2026-09-02T08:45:00Z", "location": "Hub de São Paulo", "status": "in_transit",
           "description": "Em trânsito para unidade de destino"}]
SHIPMENTS = {
    "SHP-90045": {"order_id": "ORD-2026-10023", "shipment_id": "SHP-90045", "status": "delayed",
                  "estimated_delivery": "2026-09-09", "events": EVENTS + [
                      {"timestamp": "2026-09-13T04:30:00Z", "location": "Hub de São Paulo", "status": "delayed",
                       "description": "Atraso devido a condições climáticas"}]},
    "SHP-90051": {"order_id": "ORD-2026-10024", "shipment_id": "SHP-90051", "status": "lost",
                  "estimated_delivery": "2026-09-08", "events": EVENTS + [
                      {"timestamp": "2026-09-12T12:05:00Z", "location": "Centro de triagem", "status": "lost",
                       "description": "Pacote não localizado"}]},
    "SHP-87421": {"order_id": "ORD-2026-10001", "shipment_id": "SHP-87421", "status": "in_transit",
                  "estimated_delivery": "2026-09-14", "events": EVENTS},
}
ORDERS = {
    "ORD-2026-10023": {"id": "ORD-2026-10023", "customer_id": "CUS-1007", "total": 7539.82},
    "ORD-2026-10024": {"id": "ORD-2026-10024", "customer_id": "CUS-1008", "total": 1200.0},
    "ORD-2026-10001": {"id": "ORD-2026-10001", "customer_id": "CUS-1001", "total": 7899.8},
    "ORD-2026-10031": {"id": "ORD-2026-10031", "customer_id": "CUS-1031", "total": 500.0},
}


class FakeApi:
    def __init__(self):
        self.approvals, self.idem, self.interactions, self.calls = {}, {}, [], []
        self.falha = None  # "500" ou "timeout" para toda chamada de logistica

    def handler(self, req: httpx.Request) -> httpx.Response:
        path, method = req.url.path.replace("/api/v1", "", 1), req.method
        self.calls.append((method, path, req.headers.get("X-Lab-Group"), req.headers.get("Idempotency-Key")))
        j = lambda code, body: httpx.Response(code, json=body)
        if path == "/lab/slow" or (self.falha == "timeout" and "shipment" in path):
            raise httpx.ReadTimeout("timeout simulado", request=req)
        if path == "/lab/error" or (self.falha == "500" and "shipment" in path):
            return j(500, {"detail": "Simulated internal server error"})
        if m := re.fullmatch(r"/shipments/(.+)", path):
            s = SHIPMENTS.get(m[1])
            return j(200, s) if s else j(404, {"detail": "Shipment not found"})
        if m := re.fullmatch(r"/orders/(.+)/shipment", path):
            s = next((s for s in SHIPMENTS.values() if s["order_id"] == m[1]), None)
            return j(200, s) if s else j(404, {"detail": "Shipment not found"})
        if m := re.fullmatch(r"/orders/(.+)", path):
            o = ORDERS.get(m[1])
            return j(200, o) if o else j(404, {"detail": "Order not found"})
        if path == "/approvals" and method == "POST":
            key = req.headers.get("Idempotency-Key")
            if key in self.idem:
                return j(200, {"approval_id": self.idem[key], "status": self.approvals[self.idem[key]]["status"]})
            aid = f"APR-{1000 + len(self.approvals) + 1}"
            self.approvals[aid] = {"approval_id": aid, **json.loads(req.content), "status": "pending",
                                   "decision": None, "comment": None, "decided_by": None}
            self.idem[key] = aid
            return j(201, {"approval_id": aid, "status": "pending"})
        if m := re.fullmatch(r"/approvals/([^/]+)", path):
            a = self.approvals.get(m[1])
            return j(200, a) if a else j(404, {"detail": "Approval not found"})
        if m := re.fullmatch(r"/approvals/([^/]+)/decision", path):
            a = self.approvals.get(m[1])
            if not a:
                return j(404, {"detail": "Approval not found"})
            if a["status"] != "pending":
                return j(409, {"detail": "Approval already decided"})
            body = json.loads(req.content)
            a.update(status=body["decision"], decision=body["decision"], comment=body.get("comment"),
                     decided_by="supervisor.ops@quantum.example")
            return j(200, a)
        if path == "/interactions" and method == "POST":
            self.interactions.append(json.loads(req.content))
            return j(201, {"interaction_id": f"INT-{len(self.interactions)}", "created_at": "2026-09-13T10:00:00"})
        return j(404, {"detail": "Not found"})


@pytest.fixture(autouse=True)
def api(tmp_path, monkeypatch):
    fake = FakeApi()
    monkeypatch.setattr(settings, "db_path", str(tmp_path / "cupons.sqlite3"))
    monkeypatch.setattr(settings, "scenario", "")
    monkeypatch.setattr(settings, "llm_provider", "none")
    monkeypatch.setattr(settings, "notify_webhook_url", "")
    monkeypatch.setattr(qc_http, "BACKOFF", (0.0, 0.0))  # testes nao esperam o backoff real
    qc_http.set_transport(httpx.MockTransport(fake.handler))
    yield fake
    qc_http.set_transport(None)
