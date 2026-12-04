---
tipo: pop
dono: mantenedor
revisado_em: 2026-12-02
---
# Revisar as propostas da caixa de entrada

## Quando usar

Uma vez por dia, ou quando o bot Huggs Central avisar que há propostas pendentes.

## Passos

1. Pedir ao bot Huggs Central o resumo das propostas pendentes, agrupadas por origem.
2. Para cada proposta, aprovar (vira nota com `status: ativo` no lugar definitivo) ou recusar (vai para
   `inbox/_recusadas/`).
3. Recusar sempre: texto de terceiro, assunto pessoal que não ajuda o assistente, dado de empregador sem
   classificação.
4. Rodar `cli.py sync` depois das aprovações.

## Como saber que deu certo

`listar_propostas` volta vazio para o dia, e `cli.py sync` termina com código 0.
