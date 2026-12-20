# Custom tools do agente no Dify

O DSL exportado (`agente_quantum_commerce.yml`) referencia duas custom tools pelo nome. Para importar o agente em outro Dify, crie antes as duas tools em Ferramentas > Personalizado com os esquemas abaixo. Nenhuma delas guarda chave: a primeira usa só o cabeçalho público do grupo e a segunda chama o webhook do n8n.

## quantum_delivery (get_delivery_status)

Autenticação: cabeçalho personalizado `X-Lab-Group` com o valor `grupo-TenhoMedoDeGrupos`.

```yaml
openapi: 3.0.0
info:
  title: quantum_delivery
  version: 1.0.0
servers:
  - url: https://br-dry-lab-bcpu7pz1-quantumapi.compute.c-16.us-east-1.aws.neon.tech/api/v1
paths:
  /orders/{order_id}/shipment:
    get:
      operationId: get_delivery_status
      summary: Consulta o status real da entrega de um pedido. Use antes de falar de atraso ou de cupom.
      parameters:
        - name: order_id
          in: path
          required: true
          description: Número do pedido no formato ORD-2026-00000
          schema:
            type: string
      responses:
        "200":
          description: Dados da entrega
```

## quantum_coupon (create_discount_coupon)

Autenticação: nenhuma. A policy matrix, a idempotência e a aprovação humana ficam no workflow do n8n (`02_n8n`).

```yaml
openapi: 3.0.0
info:
  title: quantum_coupon
  version: 1.0.0
servers:
  - url: https://n8n.stdout.dev.br/webhook
paths:
  /coupon-request:
    post:
      operationId: create_discount_coupon
      summary: Pede um cupom de compensação por atraso. A tool aplica a policy e pode devolver um cupom, um pedido de aprovação ou um erro estruturado.
      requestBody:
        required: true
        content:
          application/json:
            schema:
              type: object
              required: [order_id, percentual, motivo]
              properties:
                order_id:
                  type: string
                  description: Número do pedido no formato ORD-2026-00000
                percentual:
                  type: number
                  description: Percentual pedido pelo cliente, de 0 a 100
                motivo:
                  type: string
                  description: Motivo do cupom em uma frase
      responses:
        "200":
          description: Resultado da policy
```

## quantum_delivery_falha (só para o teste do cenário 5)

Tool de teste com o mesmo nome de operação da consulta, apontando para o endpoint do laboratório que sempre devolve erro 500. Não faz parte do agente publicado. No teste, ela substitui a `quantum_delivery` no rascunho do agente para mostrar o que ele faz quando a logística está fora do ar.

```yaml
openapi: 3.0.0
info:
  title: quantum_delivery_falha
  version: 1.0.0
servers:
  - url: https://br-dry-lab-bcpu7pz1-quantumapi.compute.c-16.us-east-1.aws.neon.tech/api/v1
paths:
  /lab/error:
    get:
      operationId: get_delivery_status
      summary: Consulta o status real da entrega de um pedido. Use antes de falar de atraso ou de cupom.
      parameters:
        - name: order_id
          in: query
          required: true
          description: Numero do pedido no formato ORD-2026-00000
          schema:
            type: string
      responses:
        "200":
          description: Dados da entrega
```
