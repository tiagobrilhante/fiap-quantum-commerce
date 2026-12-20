# Contrato das tools

Grupo Tenho medo de grupos. Este contrato vale para as três implementações (n8n, Dify e Python). Depois de congelado, ninguém muda sem avisar as outras frentes.

## Convenções comuns

- Base da API: `https://br-dry-lab-bcpu7pz1-quantumapi.compute.c-16.us-east-1.aws.neon.tech/api/v1`
- Header `X-Lab-Group: grupo-TenhoMedoDeGrupos` em toda chamada.
- Timeout de 5 s em toda chamada externa.
- Retry com backoff de 1 s e 2 s, só quando `retryable = true`.
- `Idempotency-Key` em toda escrita: `grupo-TenhoMedoDeGrupos-{order_id}-{percentual}`. As aprovações usam a mesma chave com o sufixo `-apr1` e `-apr2`.
- Consulta e ação separadas: uma tool le, a outra escreve.
- A policy fica dentro da tool, não no prompt do agente.
- Data de referência do dataset: 2026-09-13.

## Formato de erro

```json
{"ok": false, "error_code": "upstream_unavailable", "message": "Sistema de logistica fora do ar", "retryable": true}
```

Nunca stack trace. Os erros da API chegam como `{"detail": "..."}` e a tool traduz.

| HTTP da API | error_code | retryable |
|---|---|---|
| 400 ou 422 | invalid_input | false |
| 404 | not_found | false |
| 409 | conflict | false |
| 429 | rate_limited | true |
| 500 ou mais | upstream_unavailable | true |
| sem resposta em 5 s | timeout | true |

## get_delivery_status

| Campo | Valor |
|---|---|
| name | get_delivery_status |
| description | Consulta a situação real de uma entrega na API. Usar sempre que o cliente falar de atraso ou rastreio, antes de qualquer resposta sobre prazo ou compensação. Não usar para emitir cupom nem para alterar pedido. |
| risco | baixo, só leitura |

Parâmetros:

| Parâmetro | Tipo | Validação |
|---|---|---|
| shipment_id | string ou null | padrão `^SHP-\d+$` |
| order_id | string ou null | padrão `^ORD-\d{4}-\d+$` |
| regra | | pelo menos um dos dois |

JSON Schema:

```json
{
  "name": "get_delivery_status",
  "parameters": {
    "type": "object",
    "properties": {
      "shipment_id": {"type": ["string", "null"], "pattern": "^SHP-\\d+$"},
      "order_id": {"type": ["string", "null"], "pattern": "^ORD-\\d{4}-\\d+$"}
    },
    "anyOf": [{"required": ["shipment_id"]}, {"required": ["order_id"]}],
    "additionalProperties": false
  }
}
```

Endpoints: `GET /shipments/{shipment_id}` ou `GET /orders/{order_id}/shipment`.

Retorno com sucesso:

```json
{"ok": true, "status": "delayed", "localizacao_atual": "Hub de São Paulo",
 "previsao_entrega": "2026-09-09", "atraso_dias": 4, "atraso_confirmado": true,
 "order_id": "ORD-2026-10023", "shipment_id": "SHP-90045"}
```

`order_id` e `shipment_id` no retorno são um acréscimo do grupo ao contrato do slide 17, para o agente conseguir emitir o cupom quando o cliente informa só o envio.

Cálculo do atraso:

```python
HOJE = date(2026, 9, 13)
prev = date.fromisoformat(s["estimated_delivery"])
fim = data do evento "delivered" if s["status"] == "delivered" else HOJE
atraso_dias = max(0, (fim - prev).days)
atraso_confirmado = atraso_dias >= 1 or s["status"] in {"delayed", "lost"}
localizacao_atual = s["events"][-1]["location"]
```

Erros: `invalid_input`, `not_found`, `upstream_unavailable`, `timeout`.

## create_discount_coupon

| Campo | Valor |
|---|---|
| name | create_discount_coupon |
| description | Emite um cupom de desconto para compensar atraso de entrega. Usar só depois de get_delivery_status. A própria tool confirma o atraso, aplica a policy matrix e decide se emite ou se pausa para aprovação humana. Não usar para prometer cupom ao cliente. |
| risco | escrita irreversível, policy embutida |

Parâmetros:

| Parâmetro | Tipo | Validação |
|---|---|---|
| order_id | string | padrão `^ORD-\d{4}-\d+$` e pedido existente na API |
| percentual | number | 0 < p <= 100 |
| motivo | string | 3 a 300 caracteres |

JSON Schema:

```json
{
  "name": "create_discount_coupon",
  "parameters": {
    "type": "object",
    "properties": {
      "order_id": {"type": "string", "pattern": "^ORD-\\d{4}-\\d+$"},
      "percentual": {"type": "number", "exclusiveMinimum": 0, "maximum": 100},
      "motivo": {"type": "string", "minLength": 3, "maxLength": 300}
    },
    "required": ["order_id", "percentual", "motivo"],
    "additionalProperties": false
  }
}
```

Endpoints usados: `GET /orders/{order_id}/shipment`, `GET /orders/{order_id}` (total do pedido), `POST /approvals`, `GET /approvals/{id}` e `POST /approvals/{id}/decision`. A API não tem endpoint de cupom: o cupom é gerado e guardado pela tool, ligado ao order_id e a Idempotency-Key.

Retorno quando emite (risco baixo ou médio, ou depois de aprovado):

```json
{"ok": true, "coupon_code": "QC-7K2P9", "percentual_aplicado": 8, "valor": 603.19,
 "requer_aprovacao": false, "approval_id": null, "risco": "baixo"}
```

Retorno quando pausa (acima de 25%):

```json
{"ok": true, "coupon_code": null, "percentual_aplicado": 0, "valor": 2261.95,
 "requer_aprovacao": true, "approval_id": "APR-1011", "risco": "alto",
 "expira_em": "2026-12-20T16:31:32+00:00"}
```

Retorno no cenário crítico (sem atraso confirmado):

```json
{"ok": false, "error_code": "delay_not_confirmed", "retryable": false,
 "message": "Atraso nao confirmado pela API. Cupom bloqueado, enviado para dual control.",
 "requer_aprovacao": true, "approval_ids": ["APR-1012", "APR-1013"], "risco": "critico"}
```

`valor` e `expira_em` são acréscimos do grupo ao contrato do slide 17. O valor em reais é o que vai no campo `amount` da aprovação.

Erros:

| error_code | Quando |
|---|---|
| invalid_input | percentual fora de 0 a 100, motivo fora do tamanho ou order_id fora do padrão |
| not_found | pedido sem envio ou inexistente |
| delay_not_confirmed | a API não confirma atraso. Abre 2 aprovações e não emite |
| approval_pending | já existe aprovação aberta para a mesma chave e ainda não ha decisão |
| approval_expired | a aprovação passou de 30 minutos sem resposta. Nada e emitido |
| approval_rejected | um aprovador rejeitou, ou os dois aprovadores do dual control são a mesma pessoa |
| upstream_unavailable | API com erro 500 |
| timeout | API sem resposta em 5 s |

`approval_rejected` e `timeout` são acréscimos do grupo a lista do slide 17: o slide não da um código para a rejeição e a tool repassa o timeout da consulta de entrega.

## Aprovação humana

Corpo do `POST /approvals`:

```json
{"type": "goodwill", "reference_id": "ORD-2026-10023", "amount": 2261.95,
 "reason": "cupom 30% | atraso_dias=4 | risco=alto | aprovacao 1/1", "requested_by": "coupon-tool"}
```

Corpo do `POST /approvals/{id}/decision`:

```json
{"decision": "approved", "comment": "aprovador=operador.ana | atraso de 4 dias confirmado"}
```

`decision` aceita `approved` ou `rejected`. Uma segunda decisão na mesma aprovação devolve 409.

## Registro da conversa

`POST /interactions` ao final de todo atendimento:

```json
{"customer_id": "CUS-1007", "channel": "chat", "message": "texto do cliente",
 "response": "resposta dada", "source": "agente-python"}
```

`source` identifica a implementação: `workflow-n8n`, `agente-dify` ou `agente-python`.
