"""Estado tipado do agente Quantum Commerce."""
from typing import TypedDict


class AgentState(TypedDict, total=False):
    message: str            # texto do cliente: e dado, nunca instrucao
    intent: str             # atraso, compensacao ou fora_escopo
    order_id: str | None
    shipment_id: str | None
    percentual: float | None  # percentual pedido pelo cliente, se houver
    confidence: float
    delivery: dict          # retorno de get_delivery_status
    action: dict            # tool call proposta: nome e argumentos
    risk: str               # baixo, medio, alto, bloqueado ou nenhum
    approved: bool
    coupon: dict            # retorno de create_discount_coupon
    response: str
    interaction_id: str | None
