# Policy matrix final

Grupo Tenho medo de grupos. Esta é a versão final da policy, congelada antes da construção das três implementações. Os limiares são os dos slides da aula 6. As decisões que os slides deixaram para o grupo estão justificadas abaixo.

## Matriz

| Ação | Condição | Risco | Autonomia | Ponto humano | Quem aprova | A tool devolve |
|---|---|---|---|---|---|---|
| Consultar status de entrega | qualquer pedido | Baixo | Automático | nenhum | ninguém | dados da entrega |
| Emitir cupom | atraso confirmado e percentual até 10% | Baixo | Automático | nenhum | ninguém | coupon_code |
| Emitir cupom | atraso confirmado e percentual acima de 10% até 25% | Médio | Automático com notificação | on-the-loop | operador de logística revisa depois | coupon_code e evento de notificação |
| Emitir cupom | atraso confirmado e percentual acima de 25% | Alto | Bloqueado até revisão | in-the-loop | 1 operador de logística | requer_aprovacao e approval_id |
| Emitir cupom | atraso não confirmado pela API | Crítico | Bloqueado | dual control | 2 operadores de logística diferentes | delay_not_confirmed e 2 approvals |

## Ordem de avaliação dentro de create_discount_coupon

1. Valida a entrada. Percentual fora de 0 a 100 ou motivo fora de 3 a 300 caracteres vira invalid_input e nenhuma chamada é feita.
2. Confirma o atraso chamando get_delivery_status. Sem atraso no sistema, o caso é crítico, qualquer que seja o percentual.
3. Classifica o risco só pelo percentual. O texto do motivo, a confiança do modelo e a insistência do cliente não entram na conta.
4. Emite com Idempotency-Key ou abre a aprovação em /approvals.

## Decisões do grupo e justificativa

| Decisão | Valor | Por que |
|---|---|---|
| Atraso significativo | 1 dia ou mais depois da previsão, ou status delayed ou lost | É a regra sugerida no slide 21. Um dia já quebra a promessa de entrega feita ao cliente, e os status delayed e lost são a própria transportadora admitindo o problema. |
| Data de referência | 2026-09-13 | O dataset da API está congelado nessa data. Usar o relógio real faria todo pedido parecer atrasado. |
| Limite do automático | 10% | No pedido de R$ 7.899,80 do case isso dá R$ 790. É um custo que a empresa absorve sem revisão e que resolve a maioria das reclamações na hora. |
| Limite do emite e notifica | 25% | Até R$ 1.975 no mesmo pedido. O valor já pesa, mas o cupom pode ser invalidado depois (compensating action), então revisar depois é mais eficiente que travar o atendimento. |
| Acima de 25% | aprovação prévia | Acima disso o prejuízo de um erro passa de R$ 2 mil por pedido e a decisão deixa de ser rotina. |
| Cupom padrão | 10% | Quando o atraso está confirmado e o cliente não pede um percentual, o agente oferece o teto do automático. |
| Prazo da aprovação | 30 minutos | O cliente está esperando uma resposta no chat. Depois de 30 minutos sem decisão, a aprovação expira, é fechada na API como rejeitada com o motivo e o cupom não é emitido. |
| Comportamento padrão sem resposta | não emitir | Na dúvida, o sistema falha para o lado seguro: nenhum cupom sai sem um sim explícito. |
| Quem aprova | operador de logística | É quem consegue conferir o status real da entrega. No dual control são dois operadores diferentes. |
| Identificação do aprovador | comment com aprovador=nome | A API grava o mesmo decided_by para todos, então o nome vai no comment. A tool rejeita se os dois nomes do dual control forem iguais. |
| Uma rejeição | encerra | Vale para os dois níveis. No dual control basta um dos dois rejeitar. |

## O que o aprovador vê

Ação proposta (create_discount_coupon), argumentos (order_id e percentual), evidência da API (status, previsão, atraso_dias e localização), valor do cupom em reais, risco e prazo de expiração.

## Audit trail

Cinco campos por decisão: quem, quando, o que, por que e resultado. A trilha fica em dois lugares: nos eventos e approvals da API, filtrados pelo X-Lab-Group do grupo, e no registro local de cada implementação.

## Caminhos de erro

| Situação | error_code | retryable | O que o atendimento faz |
|---|---|---|---|
| ID fora do padrão ou ausente | invalid_input | false | pede o número do pedido |
| Pedido ou envio inexistente (404) | not_found | false | pede o número do pedido |
| API com erro 500 | upstream_unavailable | true | 2 retries com backoff de 1 s e 2 s, depois fila humana |
| API sem resposta em 5 s | timeout | true | 2 retries, depois fila humana |
