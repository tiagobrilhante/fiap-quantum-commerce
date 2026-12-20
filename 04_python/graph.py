"""Grafo do agente (LangGraph): pausa antes do cupom de risco e retoma depois."""
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph

import nodes
from state import AgentState


def build_app(checkpointer=None):
    builder = StateGraph(AgentState)
    for nome in ("classify", "get_delivery", "plan_coupon", "approval", "execute_coupon", "respond"):
        builder.add_node(nome, getattr(nodes, nome))
    builder.add_edge(START, "classify")
    builder.add_edge("classify", "get_delivery")
    builder.add_conditional_edges("get_delivery", nodes.route_delivery, {"ok": "plan_coupon", "erro": "respond"})
    builder.add_conditional_edges("plan_coupon", nodes.route_risk,
                                  {"baixo": "execute_coupon", "medio": "execute_coupon", "alto": "approval",
                                   "bloqueado": "respond", "nenhum": "respond"})
    builder.add_conditional_edges("approval", nodes.route_approval, {"sim": "execute_coupon", "nao": "respond"})
    builder.add_edge("execute_coupon", "respond")
    builder.add_edge("respond", END)
    return builder.compile(checkpointer=checkpointer or InMemorySaver())


def mermaid() -> str:
    return build_app().get_graph().draw_mermaid()
