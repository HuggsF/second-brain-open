---
id: ADR-008
status: proposto
data: 2026-12-03
---
# Política de autonomia: a triagem de baixo risco se aprova sozinha

## Contexto

Toda triagem precisa de um `aprovada_por` humano, e a demanda para em `intake` até o mantenedor agir. A
maior parte do que chega é correção pequena ou mudança leve, com critério de sucesso claro, e esperar o
mantenedor nelas só atrasa. O que é arriscado (regra de negócio, integração, produção, custo alto) precisa
continuar com ele.

## Decisão

Uma política em código (`core/politica.py`), determinística e testada, não um agente, aprova a triagem com
o ator `politica` quando **todos** os critérios valem:

1. a trilha é `correcao_direta` ou `leve`;
2. a triagem não tem erro com `aprovada_por = "politica"`: nenhuma pergunta sem resposta e nenhum "sim"
   proibido na trilha (na `leve`, isso inclui `criterios_de_aceite` preenchido);
3. há critério de sucesso medível: o artefato `criterio_sucesso` com `metrica`, `linha_base` e `alvo`;
4. a triagem não marca `toca_producao`;
5. T3 é não e T4 é sim, mesmo com rebaixamento registrado;
6. a estimativa (o teto por demanda do perfil) cabe no disponível do dia, do mês, do agente e da demanda,
   e o disponível é maior que zero;
7. há menos de 2 demandas em andamento (`spike`, `spec`, `dev` ou `review`);
8. o sistema não está pausado.

Com aprovação, a política grava a triagem aprovada por `politica` e move a demanda para `spike` pelo mesmo
portão de sempre; se o portão recusar (o catálogo de produtos, por exemplo), desfaz a aprovação e recusa.
Cada decisão vai à tabela `decisoes_politica` com os motivos, só quando muda, e gera o evento
`politica.decidiu` (sem texto). O comando é `cli.py politica avaliar [--demanda ID] [--aplicar]`.

Vai sempre ao mantenedor, com o motivo:
- T3 = sim (integração ou automação) e T4 = não (mudança grande);
- o que toca banco ou servidor de produção;
- estimativa acima do disponível, o que inclui o teto por demanda; sem orçamento no perfil, nada passa.

Os freios continuam: a pausa, os tetos do orçamento e o limite de 2 demandas em andamento. Merge e deploy
continuam só pelo lote que o mantenedor aprova no digest; a política só abre o `intake -> spike`.

## Opções consideradas

1. **Manter toda aprovação com o mantenedor.** Seguro, mas a demanda pequena espera dias por um clique.
2. **Um agente decide.** Não é reproduzível nem testável critério a critério, e erra calado.
3. **Aprovar também a trilha `completa` com estimativa baixa.** Ela pede regra, visão e aceite da área,
   que só o mantenedor dá.
4. **Política em código com critérios fixos (escolhida).** Cada critério é uma linha e um teste, e o
   motivo da recusa sai pronto para o digest.

## Consequências

- O portão aceita o ator `politica` como aprovador da triagem; quem audita vê a decisão e o motivo em
  `decisoes_politica` e a mudança de fase com `quem = politica`.
- O aviso ao próprio mantenedor e as decisões da política sobre as demandas dele deixam de ser não-meta
  (`01-visao.md`); envio a terceiros continua fora.
- O digest lê as recusadas em `pendentes_do_mantenedor`, uma linha por mudança de decisão, não por volta.
- Um critério novo é uma linha em `avaliar` e um teste; afrouxar um deles pede outra ADR.
