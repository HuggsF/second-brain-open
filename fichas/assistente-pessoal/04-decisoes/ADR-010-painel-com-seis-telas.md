---
id: ADR-010
status: aceito
data: 2026-12-04
---
# O painel fica com seis telas, cada uma com feature e roadmap próprios

## Contexto

O porte do painel trouxe onze itens de menu. Medidos na VPS em 04/12: nenhum chamado, nenhum anexo, o
executor de código desligado e nenhum dono em `HUGGSOS_DONOS`. Várias telas ficavam vazias ou repetiam o
que outra já mostrava (o Início repetia a barra de pendências; a Busca repetia o leitor de Notas; o
Atuando repetia o quadro). O mantenedor pediu uma limpeza por YAGNI: tela sem propósito concreto, ou
redundante, sai.

## Decisão

O menu fica com Demandas (tela inicial, em `/`), Caixa, Notas (com a busca dentro), Projetos, Execuções
e Custo. A colaboradora vê Demandas e Projetos. Saem Início, Busca, Atuando, Chamados e Artefatos; as
rotas da API delas continuam no backend até uma limpeza própria.

Cada tela que ficou tem uma página em `docs/painel/` com propósito, estudo de mercado com as fontes,
requisitos com critério de aceite, métrica e roadmap em três ondas. Item que não mover a métrica em duas
semanas sai na onda seguinte.

## Opções consideradas

- Manter as onze telas e só esconder as vazias: o código e os testes continuariam pagos sem uso.
- Manter Chamados para a colaboradora abrir pedidos pelo painel: hoje ela não usa, e demanda nova já
  entra pelo Telegram (ADR-009). Volta se ela pedir.
- Juntar tudo numa tela só: perderia a separação por papel (a colaboradora não pode ver Caixa nem Custo).

## Consequências

- Demanda nova entra só pelo Telegram (Huggs Central); o painel não tem formulário de criação.
- Links antigos para `/busca`, `/atuando`, `/chamados` e `/artefatos` caem em "página não encontrada";
  `/demandas` continua valendo.
- Rotas da API sem tela (chamados, atuando, artefatos avulsos) ficam como dívida declarada.
