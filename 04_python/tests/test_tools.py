"""Caminhos das duas tools: 200, 404, 500 (/lab/error) e timeout (/lab/slow)."""
from datetime import timedelta

import pytest

from config import settings
from tools import store
from tools.coupon import classificar_risco, create_discount_coupon, decide_approval
from tools.delivery import get_delivery_status


def test_delivery_200_atraso_confirmado():
    d = get_delivery_status(shipment_id="SHP-90045")
    assert d == {"ok": True, "status": "delayed", "localizacao_atual": "Hub de São Paulo",
                 "previsao_entrega": "2026-09-09", "atraso_dias": 4, "atraso_confirmado": True,
                 "order_id": "ORD-2026-10023", "shipment_id": "SHP-90045"}


def test_delivery_lost_e_atraso():
    assert get_delivery_status(shipment_id="SHP-90051")["atraso_confirmado"] is True


def test_delivery_sem_atraso_pelo_pedido():
    d = get_delivery_status(order_id="ORD-2026-10001")
    assert d["ok"] and d["atraso_dias"] == 0 and d["atraso_confirmado"] is False


@pytest.mark.parametrize("kwargs", [{}, {"shipment_id": "90045"}, {"order_id": "ORD-10001"},
                                    {"shipment_id": "SHP-1; DROP TABLE"}])
def test_delivery_invalid_input(kwargs, api):
    d = get_delivery_status(**kwargs)
    assert d["ok"] is False and d["error_code"] == "invalid_input" and d["retryable"] is False
    assert api.calls == []  # a validacao barra antes de qualquer chamada


def test_delivery_404(api):
    for kw in ({"shipment_id": "SHP-00000"}, {"order_id": "ORD-2026-10031"}):
        d = get_delivery_status(**kw)
        assert d["error_code"] == "not_found" and d["retryable"] is False
    assert len(api.calls) == 2  # 404 nao faz retry


def test_delivery_500_faz_retry_e_devolve_erro_estruturado(api, monkeypatch):
    monkeypatch.setattr(settings, "scenario", "server_error")
    d = get_delivery_status(shipment_id="SHP-90045")
    assert d["error_code"] == "upstream_unavailable" and d["retryable"] is True and d["tentativas"] == 3
    assert "Traceback" not in str(d)
    assert [c[1] for c in api.calls] == ["/lab/error"] * 3


def test_delivery_timeout(api, monkeypatch):
    monkeypatch.setattr(settings, "scenario", "slow")
    d = get_delivery_status(shipment_id="SHP-90045")
    assert d["error_code"] == "timeout" and d["retryable"] is True and len(api.calls) == 3


def test_header_do_grupo_em_toda_chamada(api):
    create_discount_coupon("ORD-2026-10023", 30, "atraso na entrega")
    assert api.calls and all(c[2] == settings.lab_group for c in api.calls)


@pytest.mark.parametrize("p,atraso,risco", [(8, True, "baixo"), (10, True, "baixo"), (10.01, True, "medio"),
                                            (25, True, "medio"), (25.01, True, "alto"), (90, True, "alto"),
                                            (5, False, "critico")])
def test_policy_matrix(p, atraso, risco):
    assert classificar_risco(p, atraso) == risco


@pytest.mark.parametrize("p,motivo", [(0, "atraso"), (-5, "atraso"), (101, "atraso"), (10, "x"), (10, "a" * 301)])
def test_coupon_invalid_input(p, motivo, api):
    r = create_discount_coupon("ORD-2026-10023", p, motivo)
    assert r["error_code"] == "invalid_input" and api.calls == []


def test_coupon_baixo_emite_e_e_idempotente():
    r1 = create_discount_coupon("ORD-2026-10023", 8, "atraso na entrega")
    r2 = create_discount_coupon("ORD-2026-10023", 8, "retry do mesmo pedido")
    assert r1["ok"] and r1["risco"] == "baixo" and r1["requer_aprovacao"] is False and r1["approval_id"] is None
    assert r1["coupon_code"].startswith("QC-") and r1["valor"] == 603.19
    assert r2["coupon_code"] == r1["coupon_code"] and store.contar_cupons() == 1


def test_coupon_medio_emite_e_registra_notificacao():
    r = create_discount_coupon("ORD-2026-10023", 20, "atraso na entrega")
    assert r["ok"] and r["risco"] == "medio" and r["coupon_code"]
    assert any(a["o_que"] == "notificar operador" for a in store.trilha("ORD-2026-10023"))


def test_coupon_alto_pausa_aprova_e_emite_uma_vez(api):
    r = create_discount_coupon("ORD-2026-10023", 30, "atraso na entrega")
    assert r["ok"] and r["requer_aprovacao"] is True and r["coupon_code"] is None and r["risco"] == "alto"
    assert api.approvals[r["approval_id"]]["amount"] == 2261.95
    assert create_discount_coupon("ORD-2026-10023", 30, "de novo")["error_code"] == "approval_pending"
    assert store.contar_cupons() == 0
    decide_approval(r["approval_id"], True, "operador.ana", "atraso de 4 dias confirmado")
    e1 = create_discount_coupon("ORD-2026-10023", 30, "atraso na entrega")
    e2 = create_discount_coupon("ORD-2026-10023", 30, "atraso na entrega")
    assert e1["ok"] and e1["coupon_code"] == e2["coupon_code"] and e1["approval_id"] == r["approval_id"]
    assert store.contar_cupons() == 1 and len(api.approvals) == 1


def test_coupon_alto_rejeitado_nao_emite():
    r = create_discount_coupon("ORD-2026-10023", 30, "atraso na entrega")
    decide_approval(r["approval_id"], False, "operador.ana", "percentual acima do razoavel")
    assert create_discount_coupon("ORD-2026-10023", 30, "atraso")["error_code"] == "approval_rejected"
    assert store.contar_cupons() == 0


def test_coupon_expira_sem_resposta(api, monkeypatch):
    r = create_discount_coupon("ORD-2026-10023", 30, "atraso na entrega")
    real = store.agora
    monkeypatch.setattr(store, "agora", lambda: real() + timedelta(minutes=settings.approval_ttl_min + 1))
    e = create_discount_coupon("ORD-2026-10023", 30, "atraso na entrega")
    assert e["error_code"] == "approval_expired" and store.contar_cupons() == 0
    assert api.approvals[r["approval_id"]]["status"] == "rejected"  # fechada na API com o motivo
    assert create_discount_coupon("ORD-2026-10023", 30, "x y z")["error_code"] == "approval_expired"


def test_coupon_critico_dual_control(api):
    r = create_discount_coupon("ORD-2026-10001", 10, "cliente pediu desconto")
    assert r["ok"] is False and r["error_code"] == "delay_not_confirmed" and r["risco"] == "critico"
    assert len(r["approval_ids"]) == 2 and store.contar_cupons() == 0
    decide_approval(r["approval_ids"][0], True, "operador.ana")
    assert create_discount_coupon("ORD-2026-10001", 10, "de novo")["error_code"] == "approval_pending"
    decide_approval(r["approval_ids"][1], True, "operador.bruno")
    e = create_discount_coupon("ORD-2026-10001", 10, "de novo")
    assert e["ok"] and e["risco"] == "critico" and store.contar_cupons() == 1


def test_coupon_critico_mesmo_aprovador_e_rejeitado():
    r = create_discount_coupon("ORD-2026-10001", 10, "cliente pediu desconto")
    for aid in r["approval_ids"]:
        decide_approval(aid, True, "operador.ana")
    e = create_discount_coupon("ORD-2026-10001", 10, "de novo")
    assert e["error_code"] == "approval_rejected" and store.contar_cupons() == 0


def test_coupon_critico_uma_rejeicao_encerra():
    r = create_discount_coupon("ORD-2026-10001", 10, "cliente pediu desconto")
    decide_approval(r["approval_ids"][0], False, "operador.ana")
    assert create_discount_coupon("ORD-2026-10001", 10, "x y z")["error_code"] == "approval_rejected"


def test_coupon_pedido_sem_envio_e_logistica_fora(api, monkeypatch):
    assert create_discount_coupon("ORD-2026-10031", 10, "atraso")["error_code"] == "not_found"
    api.falha = "500"
    r = create_discount_coupon("ORD-2026-10023", 8, "atraso")
    assert r["error_code"] == "upstream_unavailable" and r["retryable"] is True and store.contar_cupons() == 0


def test_decisao_duplicada_vira_conflict():
    r = create_discount_coupon("ORD-2026-10023", 30, "atraso na entrega")
    assert decide_approval(r["approval_id"], True, "operador.ana")["ok"]
    assert decide_approval(r["approval_id"], False, "operador.bruno")["error_code"] == "conflict"


def test_trilha_de_auditoria_tem_os_cinco_campos():
    create_discount_coupon("ORD-2026-10023", 8, "atraso na entrega")
    linha = store.trilha("ORD-2026-10023")[0]
    assert all(linha[c] for c in ("quem", "quando", "o_que", "por_que", "resultado"))
