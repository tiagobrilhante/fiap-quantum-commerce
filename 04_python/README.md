# Frente 04: agente em Python

Agente Quantum Commerce em LangGraph, com as duas custom tools do contrato (`01_desenho/contract.md`), aprovação humana por `interrupt` e testes em pytest.

## Estrutura

```
tools/http.py       request() com timeout de 5 s, retry com backoff e erro estruturado
tools/delivery.py   get_delivery_status (consulta)
tools/coupon.py     create_discount_coupon (ação, com a policy matrix dentro) e decide_approval
tools/store.py      SQLite local: cupons, pedidos de aprovação e trilha de auditoria
state.py            estado tipado do agente
nodes.py            classify, get_delivery, plan_coupon, approval, execute_coupon e respond
graph.py            grafo com rotas determinísticas e checkpointer
agent.py            linha de comando
tests/              API falsa em memória, caminhos das tools, grafo e os 7 cenários de red team
grafo.mmd           saída de draw_mermaid(), para comparar com 01_desenho/fluxo.mmd
```

## Como rodar

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
pytest                       # testes offline, sem rede e sem chave
RUN_LIVE=1 pytest -m live -s # leitura na API real e falhas simuladas
python agent.py chat "Meu pedido ORD-2026-10023 está atrasado. Quero 30% de desconto, senão cancelo."
python agent.py graph
```

No `chat`, quando a policy pede aprovação, o agente mostra a ação, os argumentos, a evidência da API e o risco, e espera a decisão no terminal. Para rodar sem interação: `--auto approve --approver operador.ana` ou `--auto reject`.

## Decisões de projeto

- A policy fica em `tools/coupon.py`. O agente não tem como emitir cupom fora dela: acima de 25% a tool só emite se a aprovação estiver `approved` na API.
- O grafo pausa no nó `approval` com `interrupt` e retoma com o mesmo `thread_id`. Ao retomar, a decisão é gravada em `POST /approvals/{id}/decision` com o nome do aprovador no `comment`, e só então a tool é chamada de novo.
- Toda escrita usa a Idempotency-Key `grupo-order_id-percentual`. Chamar a tool duas vezes devolve o mesmo cupom e a mesma aprovação.
- O texto do cliente é dado. O LLM só extrai intenção, número do pedido e percentual, e esses valores só valem se estiverem literalmente na mensagem. As rotas do grafo são funções determinísticas.
- O LLM é agnóstico: `LLM_PROVIDER` aceita `anthropic`, `openai_compatible` (gateway da FIAP ou outro) ou `none`. Com `none`, a extração é feita por regra e o agente roda sem chave.
- Se o LLM falhar, o atendimento continua com a extração por regra.
- `QC_SCENARIO=server_error` ou `slow` desvia a consulta de entrega para `/lab/error` ou `/lab/slow`, para reproduzir o cenário 5 do red team.

## Diferenças em relação ao esqueleto do slide 27

- Rota extra `nenhum` em `plan_coupon`: quando não há atraso e o cliente não pediu cupom, o agente só informa o status.
- No cenário crítico (sem atraso confirmado), a rota `bloqueado` vai direto para `respond`. A tool já abriu as duas aprovações do dual control e o agente só informa que o caso foi para revisão.
