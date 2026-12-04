# Caixa: triagem rápida da caixa de entrada

## Propósito

Os coletores (Telegram e commits) só propõem notas; nada entra no vault sem passar aqui. A tela responde:
o que foi proposto e para onde vai cada nota. Só o mantenedor vê.

## Hoje

- Lista de propostas (título, origem, data de coleta) e leitor da proposta aberta.
- Escolha do destino (notas, decisões, diário, vagas, histórias, posts), Aprovar ou Recusar. Recusar move
  para `inbox/_recusadas/`; nada é apagado.
- Em 04/12 havia 12 propostas pendentes, muitas com o título "Assunto recorrente: …".

## Estudo de mercado (04/12)

| Produto | Padrão | Fonte |
|---|---|---|
| Readwise Reader | Fluxo Inbox → Later → Archive, uma tecla por ação e avanço automático para o próximo | https://docs.readwise.io/reader/guides/workflows/library-configuration · https://docs.readwise.io/reader/docs/faqs/navigation |
| HEY Screener | Decisão única no primeiro contato, com histórico reversível | https://hey.com/features/the-screener/ |
| Superhuman | Rótulo automático por categoria com prompt próprio | https://techcrunch.com/2025/02/19/superhuman-introduces-ai-powered-categorization-to-reduce-spammy-emails-in-your-inbox |
| Tana | A IA escolhe a etiqueta entre candidatos fixos; rajadas desligam o gatilho | https://outliner.tana.inc/docs/ai-command-nodes |
| Things | Caixa como destino padrão e "algum dia" como adiar | https://culturedcode.com/things/support/articles/2803573/ |

Não abertos: Mem, Capacities, Reflect e OmniFocus. Nenhuma fonte aberta documenta confiança numérica nem
aprendizado com aceitar e recusar; C3 e C5 são desenho próprio.

Leitura: com uma pessoa e dezenas de itens, o ganho está em velocidade (teclado) e em juntar repetidos,
não em classificação por modelo.

## Feature e requisitos

**C1. Teclado com avanço automático.** `J`/`K` navega, `A` aprova, `R` recusa, `1` a `6` escolhe o
destino; depois de aprovar ou recusar, a próxima proposta abre sozinha. Os atalhos aparecem na tela.
- Aceite: com 3 propostas, `A` na primeira aprova e abre a segunda sem clique. Atalho não age com foco
  num campo de texto.

**C2. Recorrentes agrupados.** Propostas com o mesmo título normalizado viram um cartão com "N
ocorrências" e as ações "aprovar todas" e "recusar todas", que aplicam a mesma escolha a cada uma pela
rota que já existe.
- Aceite: 5 propostas "Assunto recorrente: banco" aparecem como um cartão com 5; recusar todas move as 5
  para `_recusadas`. Teste da função pura que agrupa.

**C3. Destino sugerido por regra.** O destino vem pré-selecionado: primeiro pelo destino que propostas
com o mesmo título ou a mesma origem tiveram antes; sem histórico, pela origem (commit sugere decisões).
- Aceite: depois de aprovar "X" em decisões, a próxima proposta "X" abre com decisões selecionado.

**C4. Adiar e caixa zerada.** `S` esconde a proposta por 1 dia; o topo mostra a idade da proposta mais
antiga e "caixa zerada" quando não há nada.
- Aceite: a proposta adiada some da lista e volta no dia seguinte, sem mudar o arquivo no vault.

**C5. Lembrar esta decisão.** Ao recusar, a opção "sempre recusar este assunto" grava uma regra; o
coletor deixa de propor aquele assunto. A lista de regras fica visível e cada uma pode ser desfeita.
- Aceite: com a regra ativa, uma nova coleta do mesmo assunto não gera proposta; desfazer a regra volta a
  gerar.

## Métricas

- Tempo mediano por proposta abaixo de 10 s (C1).
- Itens na tela divididos por propostas brutas, meta 0,5 ou menos (C2).
- Aprovações sem trocar o destino sugerido, meta 70% (C3).
- Proposta mais antiga com menos de 7 dias (C4).
- Propostas recusadas por semana, em queda (C5).

## Roadmap da tela

Onda 1: C1 e C2. Onda 2: C3 e C4. Onda 3: C5.

## O que não copiar

Classificação por modelo a cada proposta (custo sem ganho com este volume), confiança numérica, caixa
dividida em abas, resumo por IA, atalhos configuráveis.
