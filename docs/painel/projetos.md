# Projetos: saúde do projeto com motivo

## Propósito

Responde "cada projeto está saudável e documentado?". É também a porta da colaboradora para os projetos
dela. Mantenedor e colaboradora veem; ela só os projetos com o papel dela na ficha.

## Hoje

- Cartão por projeto com nome, situação da ficha (verde, âmbar, vermelho ou sem auditoria, dada pelo
  validador) e barra das demandas por fase.
- Página do projeto com as seções da ficha e o quadro só daquele projeto.

## Estudo de mercado (04/12)

| Produto | Padrão | Fonte |
|---|---|---|
| Linear | Atualização com saúde (no prazo, em risco, fora) e texto; "Update Missing" quando atrasa | https://linear.app/docs/initiative-and-project-updates |
| Linear | Marcos com % calculado pelas issues | https://linear.app/docs/project-milestones |
| GitHub Projects | Roteiro com marcos e zoom de mês a ano | https://docs.github.com/en/issues/planning-and-tracking-with-projects/customizing-views-in-your-project/customizing-the-roadmap-layout |
| Basecamp | Hill chart: posição dada por julgamento humano, com histórico | https://basecamp.com/hill-charts |
| Cortex | Scorecard em que a regra que falha traz a correção | https://docs.cortex.io/standardize/scorecards/create |
| Backstage | Metadados em YAML versionados no repositório | https://backstage.io/docs/features/software-catalog/ |

Asana não foi confirmado (página truncada); Height e modelos do Notion não foram abertos.

Leitura: a situação atual mede só a ficha. Falta dizer por que está âmbar e falta o sinal humano de
andamento, que nenhum validador calcula.

## Feature e requisitos

**P1. Motivo da situação.** Abaixo do selo, as até duas primeiras regras que falharam no validador, com
o arquivo da ficha a corrigir.
- Aceite: um projeto âmbar mostra a regra e o arquivo; um verde não mostra nada. O texto vem do
  validador, sem regra duplicada no front.

**P2. Nota de status.** O mantenedor grava, por projeto, um estado (no prazo, em risco, fora) e uma
frase; a mais recente aparece no cartão com a data, e o histórico fica na página do projeto. Selo "sem
atualização" quando a última nota passa de 14 dias num projeto ativo.
- Aceite: gravar "em risco" mostra o estado no cartão para os dois papéis; só o mantenedor grava (a
  colaboradora recebe 403). Depois de 15 dias sem nota, o selo aparece.

**P3. Marcos.** Cada projeto pode ter marcos com data-alvo; demandas se ligam a um marco e o % sai das
demandas em Feito. O cartão mostra só o próximo marco.
- Aceite: um marco com 4 demandas, 1 em Feito, mostra 25%.

## Métricas

- Tempo entre ficar âmbar e voltar a verde abaixo de 1 dia (P1).
- Todo projeto ativo com nota de menos de 14 dias (P2).
- 80% dos projetos ativos com um marco (P3).

## Roadmap da tela

Onda 1: P1. Onda 2: P2. Onda 3: P3. Linha do tempo dos marcos só se P3 for usado.

## O que não copiar

Níveis bronze, prata e ouro ou pontos ponderados, hill chart interativo, lembrete por e-mail ou chat,
painéis de portfólio configuráveis, orçamento e horas por projeto, permissão por campo.
