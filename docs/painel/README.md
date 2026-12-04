# Painel do HuggsOS: telas, features e roadmap

Data: 2026-12-04. Decisão do menu: ADR-010 da ficha `assistente-pessoal`.

O painel tem seis telas. Cada uma existe por uma pergunta concreta do dia a dia; a que não responde a
nenhuma sai (YAGNI). Para cada tela que ficou houve um estudo de mercado curto (produtos comparados,
fontes abertas, o que não copiar), e dele saiu uma feature com requisitos, critérios de aceite, métrica e
roadmap. Cada página abaixo é a documentação daquela feature.

| Tela | Pergunta que ela responde | Quem vê | Feature | Página |
|---|---|---|---|---|
| Demandas (tela inicial) | O que está andando, o que está parado e o que espera por mim? | mantenedor e colaboradora | Quadro com fluxo saudável | [demandas.md](demandas.md) |
| Caixa | O que os coletores propuseram e para onde vai cada nota? | mantenedor | Triagem rápida da caixa | [caixa.md](caixa.md) |
| Notas | O que eu já sei ou decidi sobre isto? | mantenedor | Achar e ler em segundos | [notas.md](notas.md) |
| Projetos | Cada projeto está saudável e documentado? | mantenedor e colaboradora | Saúde do projeto com motivo | [projetos.md](projetos.md) |
| Execuções | O que os agentes fizeram e o que espera meu ok? | mantenedor | Aprovação de agente sem atrito | [execucoes.md](execucoes.md) |
| Custo | Quanto gastei, quanto vou gastar e com o quê? | mantenedor | Orçamento que avisa antes | [custo.md](custo.md) |

Saíram em 04/12: Início (repetia a barra de pendências), Busca (entrou em Notas), Atuando (vazia com o
executor desligado e repetia o quadro), Chamados (nenhum uso; demanda nova entra pelo Telegram) e
Artefatos (nenhum anexo; cada demanda tem a própria galeria).

## Regras que valem para todas as features

- Sem Node na VPS: o front é compilado pelo CI e baixado no deploy; o servidor só tem Python e SQLite.
- Nada de chamada paga para enfeitar tela: classificação, sugestão e ranking são regras e contas locais.
  Chamada de modelo só onde já existe (chat, triagem, agentes) e dentro do orçamento.
- O vault continua sendo a fonte da verdade; o painel lê e, para escrever, passa pela caixa ou pelas
  rotas de demanda que já checam papel e portões.
- Toda tela respeita o papel: a colaboradora só vê Demandas e Projetos, e só dos projetos dela.
- Piso tipográfico de 11 px e `prefers-reduced-motion` respeitado (inclinação e animações desligam).
- Cada feature nova entra com teste no `painel/tests` (função pura) ou em `tests/` (rota da API), incluindo
  o caminho de recusa.

## Roadmap

Três ondas. Cada onda fecha com deploy pela main e com a métrica de cada item medida duas semanas depois.
Item que não mover a métrica sai na onda seguinte.

### Onda 1: agora (esforço P, sem tabela nova)

| Tela | Item | Esforço |
|---|---|---|
| Demandas | D1 Limite de dias por fase, com destaque no cartão | P |
| Demandas | D2 Limite de WIP só visual em Dev e Revisão | P |
| Caixa | C1 Teclado com avanço automático | P |
| Caixa | C2 Assuntos recorrentes agrupados em um cartão | P |
| Notas | N1 Abrir nota pelo título (Ctrl+K) | P |
| Projetos | P1 Motivo da situação no cartão | P |
| Execuções | E1 Fila "aguardando você" no topo, com idade | P |
| Custo | $1 Aviso a 80% do dia e do mês | P |
| Custo | $2 Projeção de fim de mês | P |

### Onda 2: próximo (esforço P/M, pode criar tabela)

| Tela | Item | Esforço |
|---|---|---|
| Demandas | D3 Agente como delegado no cartão | M |
| Demandas | D4 Visões salvas (filtros nomeados) | P |
| Caixa | C3 Destino sugerido por regra | M |
| Caixa | C4 Adiar e "caixa zerada" | P |
| Notas | N2 Operadores de busca | P/M |
| Projetos | P2 Nota de status com selo "sem atualização" | P |
| Execuções | E2 Custo e tokens por passo | P |
| Execuções | E3 Expiração de aprovação esquecida | P |
| Custo | $3 Gasto por modelo e custo por demanda concluída | M |

### Onda 3: depois (esforço M/G, só se a onda 2 provar uso)

| Tela | Item | Esforço |
|---|---|---|
| Demandas | D5 Tempo de ciclo no detalhe da demanda | P |
| Caixa | C5 "Lembrar esta decisão" (regra de recusa) | M |
| Notas | N3 Citada por e menções | M |
| Notas | N4 Ranking com recência e frequência | P/M |
| Projetos | P3 Marcos com % pelas demandas | M |
| Execuções | E4 Aprovar editando os argumentos | M |
| Execuções | E5 Retomar do passo que falhou | M |
| Custo | $4 Dia fora do normal marcado no gráfico | P |

## Como ler cada página

Propósito, como está hoje, estudo de mercado (com as fontes abertas e o que ficou sem verificar),
requisitos numerados com critério de aceite, métrica, roadmap da tela e o que não copiar.
