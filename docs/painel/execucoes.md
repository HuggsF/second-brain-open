# Execuções: aprovação de agente sem atrito

## Propósito

Responde "o que os agentes fizeram e o que espera meu ok?". É onde o humano no circuito decide o passo
arriscado, com o histórico à vista. Só o mantenedor vê. O mesmo pedido chega pelo link do Telegram.

## Hoje

- Lista de execuções com objetivo, demanda e estado; o histórico de cada passo (ferramenta, argumentos,
  observação) abre ao clicar.
- No passo parado em `aguardando_aprovacao`, os argumentos aparecem e há Aprovar e Recusar.
- Em 04/12 havia 7 execuções (agente ReAct com modelo local). O executor de código está desligado.

## Estudo de mercado (04/12)

| Produto | Padrão | Fonte |
|---|---|---|
| LangGraph | `interrupt()` pausa e grava o estado; a volta aprova, edita os argumentos ou cancela | https://docs.langchain.com/oss/python/langgraph/interrupts |
| LangSmith | Custo e tokens por passo, somados no pai | https://docs.langchain.com/langsmith/cost-tracking |
| Trigger.dev | Espera com prazo: concluída ou expirada | https://trigger.dev/docs/wait-for-token |
| Temporal | Histórico em visões linha do tempo, completa e compacta; lista de falhas | https://docs.temporal.io/web-ui |
| n8n | Lista filtrada por estado (inclusive "esperando") e repetir a partir do nó que falhou | https://docs.n8n.io/workflows/executions/all-executions/ |
| GitHub Copilot agent | Log da sessão; a revisão humana acontece no PR | https://docs.github.com/en/copilot/concepts/agents/coding-agent/about-coding-agent |

Não abertos: Devin, Codex, Inngest e AgentOps.

Leitura: o essencial é que nada espere esquecido e que a decisão se tome sem ler o log inteiro.

## Feature e requisitos

**E1. Fila "aguardando você" no topo.** As execuções em `aguardando_aprovacao` ficam acima da lista, com
a idade da pausa, a ferramenta e os argumentos já abertos. O link do Telegram leva direto ao cartão.
- Aceite: com uma execução pausada e duas concluídas, a pausada aparece primeiro, com "parada há N min".

**E2. Custo e tokens por passo.** Cada passo mostra tokens e custo quando houver chamada paga; a linha da
execução mostra o total.
- Aceite: execução só com modelo local mostra custo zero; a soma dos passos bate com o total.

**E3. Expiração.** Pedido de aprovação sem resposta em 24 h passa a `expirada` e a execução para sem
agir; a expiração aparece no histórico.
- Aceite: uma pausa com 25 h vira `expirada` na próxima rodada do vigia; aprovar depois disso é recusado
  com mensagem clara.

**E4. Aprovar editando.** Além de Aprovar e Recusar, "Aprovar com estes argumentos" deixa corrigir o
JSON antes de seguir; o JSON é validado contra o esquema da ferramenta.
- Aceite: argumento inválido é recusado sem executar; o histórico guarda o original e o editado.

**E5. Retomar do passo que falhou.** Uma execução que falhou pode ser retomada a partir do último passo
bom, se as ferramentas usadas forem só de leitura; caso contrário o botão avisa e não aparece.
- Aceite: falha num passo de leitura oferece "retomar"; falha depois de uma escrita não oferece.

## Métricas

- Tempo mediano entre a pausa e a decisão (E1).
- 100% dos passos pagos com custo registrado (E2).
- Nenhuma execução parada há mais de 24 h sem expirar (E3).
- Falhas recuperadas por retomada (E5).

## Roadmap da tela

Onda 1: E1. Onda 2: E2 e E3. Onda 3: E4 e E5. A prévia de diff entra junto com o executor de código,
quando ele for ligado.

## O que não copiar

Interrupções estáticas antes e depois de cada nó, árvore de traços aninhada com inspetor em abas, visões
salvas do Temporal, URL pública de aprovação, replay determinístico.
