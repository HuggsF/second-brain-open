# Demandas: quadro com fluxo saudável

## Propósito

É a tela inicial (`/`). Responde em um olhar: o que está andando, o que está parado e o que espera por
mim. Mantenedor e colaboradora usam; a colaboradora vê só as demandas dos projetos dela.

## Hoje

- Colunas Entrada, Spike, Spec, Dev, Revisão e Feito; Bloqueadas e Canceladas numa faixa à parte.
- Cartão com código, título, projeto, selo de dias na fase atual (`days_in_current_phase`) e "aguardando".
- Filtro por código ou título. O detalhe abre no próprio quadro: mover de fase com motivo, cancelar,
  bloquear, ver as passagens da trilha e anexar arquivos.

## Estudo de mercado (04/12)

| Produto | Padrão | Fonte |
|---|---|---|
| Linear | Caixa de triagem: aceitar, recusar, duplicar ou adiar antes de o item entrar no fluxo | https://linear.app/docs/triage |
| Linear | Agente aparece como "delegado" da issue, com filtro e atividade | https://linear.app/docs/agents-in-linear |
| Linear | Visão salva a partir de qualquer filtro | https://linear.app/docs/custom-views |
| GitHub Projects | Limite por coluna só visual: o contador destaca e nunca bloqueia | https://docs.github.com/en/issues/planning-and-tracking-with-projects/customizing-views-in-your-project/customizing-the-board-layout |

Vistos só por resultado de busca (página não aberta): limite de coluna do Jira, que muda de cor sem
bloquear, e o envelhecimento de cartão do Trello. Plane, Shortcut e Height não foram pesquisados.

Leitura: o que serve a uma pessoa com agentes é sinal de envelhecimento e de excesso de trabalho em
andamento, sem bloqueio, e saber o que está nas mãos de um agente. A triagem que o Linear vende já existe
aqui como passo de triagem com trilha.

## Feature e requisitos

**D1. Limite de dias por fase.** Cada fase tem um limite de dias (padrão: Entrada 3, Spike 5, Spec 5,
Dev 7, Revisão 3) no perfil. O cartão acima do limite ganha borda e selo âmbar com "há N dias em <fase>
(limite L)".
- Aceite: com uma demanda em Revisão há 4 dias, o cartão mostra o selo âmbar; com 2 dias, não. O limite
  sai do perfil, não do código do front. Teste da função pura que decide o selo.

**D2. Limite de WIP visual.** Dev e Revisão mostram `n/limite` no cabeçalho (padrão 3 e 3); acima do
limite o contador fica vermelho. Mover continua permitido.
- Aceite: 4 demandas em Dev mostram `4/3` em vermelho e a quarta transição não é recusada.

**D3. Agente como delegado.** Quando há execução ativa na demanda, o cartão mostra o agente, o estado
(rodando ou aguardando você) e a última atividade; o filtro "com agente" lista só essas.
- Aceite: uma execução em `aguardando_aprovacao` faz o cartão mostrar "aguardando você" com link para a
  execução. Sem execução, nada aparece.

**D4. Visões salvas.** Três filtros fixos no topo: "esperando por mim", "paradas além do limite" e "por
projeto". Sem editor de visão.
- Aceite: cada filtro vira um parâmetro na URL (`?visao=...`), e abrir o link aplica o filtro.

**D5. Tempo de ciclo.** O detalhe da demanda mostra dias entre a entrada e o Feito, pelo histórico de
transições que já existe.
- Aceite: demanda concluída mostra o número; aberta mostra "em andamento há N dias".

## Métricas

- Cartões acima do limite de fase por semana, em queda (D1).
- Média de demandas em Dev menor ou igual ao limite (D2).
- Tempo entre o pedido de aprovação do agente e a decisão (D3).
- Uso semanal de cada visão; a que ninguém abrir sai (D4).

## Roadmap da tela

Onda 1: D1 e D2. Onda 2: D3 e D4. Onda 3: D5.

## O que não copiar

Regras e rodízio de triagem (servem a times), limite de WIP que bloqueia, esmaecer cartões velhos (some a
leitura), ciclos, sprints, pontos e raias, visões compartilhadas com permissão, mapa completo de atalhos.
