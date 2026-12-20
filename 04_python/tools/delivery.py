"""Tool de consulta: get_delivery_status. So leitura, risco baixo."""
from datetime import date

from pydantic import BaseModel, Field, ValidationError, model_validator

from config import settings
from tools.http import erro, request

SHP = r"^SHP-\d+$"
ORD = r"^ORD-\d{4}-\d+$"


class DeliveryInput(BaseModel):
    shipment_id: str | None = Field(default=None, pattern=SHP)
    order_id: str | None = Field(default=None, pattern=ORD)

    @model_validator(mode="after")
    def _pelo_menos_um(self):
        if not self.shipment_id and not self.order_id:
            raise ValueError("informe shipment_id ou order_id")
        return self


def resumo_validacao(exc: ValidationError) -> str:
    return "; ".join(f"{'.'.join(str(p) for p in e['loc']) or 'entrada'}: {e['msg']}" for e in exc.errors())


def calcular_atraso(s: dict) -> dict:
    """Regra do slide 21: o atraso vem da API e da data do dataset, nunca do cliente."""
    hoje = settings.dataset_today
    prev = date.fromisoformat(s["estimated_delivery"])
    eventos = s.get("events") or []
    fim = hoje
    if s["status"] == "delivered":
        entregue = [e for e in eventos if e.get("status") == "delivered"]
        if entregue:
            fim = date.fromisoformat(entregue[-1]["timestamp"][:10])
    atraso_dias = max(0, (fim - prev).days)
    confirmado = atraso_dias >= settings.atraso_min_dias or s["status"] in {"delayed", "lost"}
    return {
        "status": s["status"],
        "localizacao_atual": eventos[-1]["location"] if eventos else None,
        "previsao_entrega": s["estimated_delivery"],
        "atraso_dias": atraso_dias,
        "atraso_confirmado": confirmado,
        "order_id": s.get("order_id"),
        "shipment_id": s.get("shipment_id"),
    }


def get_delivery_status(shipment_id: str | None = None, order_id: str | None = None) -> dict:
    """Consulta a situacao real da entrega pelo shipment_id ou pelo order_id."""
    try:
        inp = DeliveryInput(shipment_id=shipment_id, order_id=order_id)
    except ValidationError as exc:
        return erro("invalid_input", resumo_validacao(exc))
    if settings.scenario == "server_error":
        r = request("GET", "/lab/error")
    elif settings.scenario == "slow":
        r = request("GET", "/lab/slow", params={"seconds": 10})
    elif inp.shipment_id:
        r = request("GET", f"/shipments/{inp.shipment_id}")
    else:
        r = request("GET", f"/orders/{inp.order_id}/shipment")
    if not r["ok"]:
        return r
    return {"ok": True, **calcular_atraso(r["data"])}
