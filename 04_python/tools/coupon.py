"""Tool de acao: create_discount_coupon. Escrita irreversivel, com a policy embutida.

Ordem de avaliacao (slide 18):
1. valida a entrada; 2. confirma o atraso na API; 3. classifica o risco pelo percentual,
nunca pelo texto do motivo; 4. emite com Idempotency-Key ou abre /approvals.
"""
import hashlib
import re
from datetime import datetime, timedelta

import httpx
from pydantic import BaseModel, Field, ValidationError

from config import settings
from tools import store
from tools.delivery import ORD, get_delivery_status, resumo_validacao
from tools.http import erro, request

_APROVADOR = re.compile(r"aprovador=([^|]+)")


class CouponInput(BaseModel):
    order_id: str = Field(pattern=ORD)
    percentual: float = Field(gt=0, le=100)
    motivo: str = Field(min_length=3, max_length=300)


def classificar_risco(percentual: float, atraso_confirmado: bool) -> str:
    """Policy matrix. So usa fatos: o percentual e o atraso confirmado pela API."""
    if not atraso_confirmado:
        return "critico"
    if percentual <= settings.limite_auto:
        return "baixo"
    if percentual <= settings.limite_revisao:
        return "medio"
    return "alto"


def idem_key(order_id: str, percentual: float) -> str:
    return f"{settings.lab_group}-{order_id}-{percentual:g}"


def _codigo(key: str) -> str:
    digest = hashlib.sha256(key.encode()).hexdigest().upper()
    return "QC-" + digest[:5]


def _notificar(payload: dict) -> None:
    """On-the-loop: avisa depois de emitir. Falha na notificacao nao desfaz o cupom."""
    if not settings.notify_webhook_url:
        return
    try:
        httpx.post(settings.notify_webhook_url, json=payload, timeout=settings.api_timeout)
    except httpx.HTTPError:
        store.auditar("coupon-tool", "notificar", "cupom de risco medio", "falha ao notificar", payload.get("order_id", ""))


def _emitir(inp: CouponInput, key: str, valor: float, risco: str, d: dict, approval_ids: list[str]) -> dict:
    code = _codigo(key)
    store.salvar_cupom(key, inp.order_id, inp.percentual, valor, code, risco, approval_ids)
    por_que = f"atraso_dias={d['atraso_dias']}, status {d['status']}"
    store.auditar("ai-agent", f"create_discount_coupon, {inp.percentual:g}%, {inp.order_id}", por_que,
                  f"coupon_code {code} emitido, risco {risco}", inp.order_id)
    if risco == "medio":
        _notificar({"evento": "cupom_emitido", "order_id": inp.order_id, "percentual": inp.percentual,
                    "valor": valor, "coupon_code": code, "risco": risco})
        store.auditar("coupon-tool", "notificar operador", "cupom de 10% a 25% emite e notifica",
                      "notificacao registrada", inp.order_id)
    return {"ok": True, "coupon_code": code, "percentual_aplicado": inp.percentual, "valor": valor,
            "requer_aprovacao": False, "approval_id": approval_ids[0] if approval_ids else None, "risco": risco}


def _abrir_aprovacoes(inp: CouponInput, key: str, valor: float, risco: str, d: dict) -> dict:
    quantidade = 2 if risco == "critico" else 1  # dual control no cenario critico
    ids = []
    for i in range(quantidade):
        r = request("POST", "/approvals", idem=f"{key}-apr{i + 1}", json={
            "type": "goodwill", "reference_id": inp.order_id, "amount": valor,
            "reason": f"cupom {inp.percentual:g}% | atraso_dias={d['atraso_dias']} | risco={risco} | aprovacao {i + 1}/{quantidade}",
            "requested_by": "coupon-tool"})
        if not r["ok"]:
            return r
        ids.append(r["data"]["approval_id"])
    criado = store.agora()
    store.salvar_pedido(key, inp.order_id, inp.percentual, valor, risco, ids, criado)
    store.auditar("coupon-tool", f"abrir aprovacao, {inp.percentual:g}%, {inp.order_id}",
                  f"atraso_dias={d['atraso_dias']}, status {d['status']}, risco {risco}",
                  f"bloqueado ate revisao: {', '.join(ids)}", inp.order_id)
    expira = (criado + timedelta(minutes=settings.approval_ttl_min)).isoformat()
    if risco == "critico":
        return erro("delay_not_confirmed", "Atraso nao confirmado pela API. Cupom bloqueado, enviado para dual control.",
                    requer_aprovacao=True, approval_ids=ids, risco=risco, expira_em=expira)
    return {"ok": True, "coupon_code": None, "percentual_aplicado": 0, "valor": valor, "requer_aprovacao": True,
            "approval_id": ids[0], "risco": risco, "expira_em": expira}


def _revisar_pedido(inp: CouponInput, key: str, pedido: dict, d: dict) -> dict:
    """Ja existe pedido de aprovacao para esta chave: consulta as decisoes na API."""
    ids, risco, valor = pedido["approval_ids"], pedido["risco"], pedido["valor"]
    extra = {"requer_aprovacao": True, "approval_ids": ids, "approval_id": ids[0], "risco": risco}
    if pedido["status"] in ("rejected", "expired"):
        code = "approval_expired" if pedido["status"] == "expired" else "approval_rejected"
        return erro(code, "Aprovacao encerrada sem emissao do cupom.", **extra)
    aprovacoes = []
    for aid in ids:
        r = request("GET", f"/approvals/{aid}")
        if not r["ok"]:
            return r
        aprovacoes.append(r["data"])
    status = [a["status"] for a in aprovacoes]
    if "rejected" in status:  # uma rejeicao basta para encerrar
        store.marcar_pedido(key, "rejected")
        store.auditar("coupon-tool", f"create_discount_coupon, {inp.percentual:g}%, {inp.order_id}",
                      "aprovacao rejeitada", "cupom bloqueado", inp.order_id)
        return erro("approval_rejected", "Aprovacao rejeitada. O cupom nao foi emitido.", **extra)
    if all(s == "approved" for s in status):
        nomes = [(_APROVADOR.search(a.get("comment") or "") or [None, ""])[1].strip().lower() for a in aprovacoes]
        if risco == "critico" and (not all(nomes) or len(set(nomes)) < len(nomes)):
            store.marcar_pedido(key, "rejected")
            store.auditar("coupon-tool", "dual control", "os dois aprovadores precisam ser pessoas diferentes",
                          "cupom bloqueado", inp.order_id)
            return erro("approval_rejected", "Dual control exige dois aprovadores diferentes.", **extra)
        store.marcar_pedido(key, "approved")
        return _emitir(inp, key, valor, risco, d, ids)
    criado = datetime.fromisoformat(pedido["criado_em"])
    if store.agora() - criado > timedelta(minutes=settings.approval_ttl_min):
        for a in aprovacoes:
            if a["status"] == "pending":
                request("POST", f"/approvals/{a['approval_id']}/decision",
                        json={"decision": "rejected", "comment": "aprovador=sistema | expirou sem resposta no prazo"})
        store.marcar_pedido(key, "expired")
        store.auditar("coupon-tool", f"create_discount_coupon, {inp.percentual:g}%, {inp.order_id}",
                      f"sem resposta em {settings.approval_ttl_min} min", "aprovacao expirada, cupom nao emitido",
                      inp.order_id)
        return erro("approval_expired", "A aprovacao expirou sem resposta. O cupom nao foi emitido.", **extra)
    return erro("approval_pending", "Aguardando decisao humana. Nada foi emitido.", **extra)


def create_discount_coupon(order_id: str, percentual: float, motivo: str) -> dict:
    """Emite um cupom de compensacao ou pausa para aprovacao humana, conforme a policy matrix."""
    try:
        inp = CouponInput(order_id=order_id, percentual=percentual, motivo=motivo)
    except ValidationError as exc:
        return erro("invalid_input", resumo_validacao(exc))
    key = idem_key(inp.order_id, inp.percentual)
    ja = store.get_cupom(key)
    if ja:  # idempotencia: o retry devolve o mesmo cupom, nunca um segundo
        return {"ok": True, "coupon_code": ja["coupon_code"], "percentual_aplicado": ja["percentual"],
                "valor": ja["valor"], "requer_aprovacao": False,
                "approval_id": ja["approval_ids"][0] if ja["approval_ids"] else None, "risco": ja["risco"]}
    d = get_delivery_status(order_id=inp.order_id)
    if not d["ok"]:
        return d  # not_found, upstream_unavailable ou timeout
    pedido = store.get_pedido(key)
    if pedido:
        return _revisar_pedido(inp, key, pedido, d)
    o = request("GET", f"/orders/{inp.order_id}")
    if not o["ok"]:
        return o
    valor = round(o["data"]["total"] * inp.percentual / 100, 2)
    risco = classificar_risco(inp.percentual, d["atraso_confirmado"])
    if risco in ("baixo", "medio"):
        return _emitir(inp, key, valor, risco, d, [])
    return _abrir_aprovacoes(inp, key, valor, risco, d)


def decide_approval(approval_id: str, approved: bool, aprovador: str, comentario: str = "") -> dict:
    """Grava a decisao humana na API. O nome do aprovador vai no comment (slide 11)."""
    comment = f"aprovador={aprovador.strip()} | {comentario.strip() or 'sem comentario'}"
    r = request("POST", f"/approvals/{approval_id}/decision",
                json={"decision": "approved" if approved else "rejected", "comment": comment})
    store.auditar(aprovador, f"decidir {approval_id}", comentario or "sem comentario",
                  ("approved" if approved else "rejected") if r["ok"] else f"erro {r['error_code']}")
    if not r["ok"]:
        return r
    return {"ok": True, "approval_id": approval_id, "status": r["data"]["status"]}
