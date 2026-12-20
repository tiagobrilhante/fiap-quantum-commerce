"""Linha de comando do agente Quantum Commerce.

  python agent.py chat "Meu pedido ORD-2026-10023 atrasou, quero 30% de desconto"
  python agent.py chat "..." --auto approve --approver operador.ana
  python agent.py graph
"""
import argparse
import json
import uuid

from langgraph.types import Command

from config import settings
from graph import build_app, mermaid


def atender(mensagem: str, auto: str | None = None, approver: str = "operador.logistica", thread_id: str | None = None):
    app = build_app()
    cfg = {"configurable": {"thread_id": thread_id or f"{settings.lab_group}-{uuid.uuid4().hex[:8]}"},
           "recursion_limit": settings.recursion_limit}
    out = app.invoke({"message": mensagem}, config=cfg)
    while "__interrupt__" in out:
        pedido = out["__interrupt__"][0].value
        print("\n[APROVACAO HUMANA NECESSARIA]")
        print(json.dumps(pedido, ensure_ascii=False, indent=2))
        escolha = auto or input("Aprovar? (s/n): ").strip().lower()
        aprovado = escolha in ("s", "sim", "approve", "y")
        out = app.invoke(Command(resume={"approved": aprovado, "approver": approver}), config=cfg)
    return out


def main():
    p = argparse.ArgumentParser(description="Agente Quantum Commerce")
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("chat")
    c.add_argument("mensagem")
    c.add_argument("--auto", choices=["approve", "reject"])
    c.add_argument("--approver", default="operador.logistica")
    sub.add_parser("graph")
    a = p.parse_args()
    if a.cmd == "graph":
        print(mermaid())
        return
    out = atender(a.mensagem, a.auto, a.approver)
    print("\nResposta ao cliente:", out["response"])
    print("Risco:", out.get("risk"), "| Cupom:", json.dumps(out.get("coupon"), ensure_ascii=False))


if __name__ == "__main__":
    main()
