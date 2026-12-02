---
id: ADR-003
status: proposto
data: 2026-12-02
---
# Coletores só propõem; nada vira nota sem revisão

## Contexto

A memória vai ser alimentada por coletores: mensagens próprias, e-mail, commits, exportações. Uma coleta
de WhatsApp feita em 2026-12-02 mostrou o problema: no meio das mensagens próprias havia textos colados de
terceiros, mensagens de teste e blocos gerados por IA, além de assuntos pessoais que não deviam ser
guardados.

## Opções consideradas

1. **Coletor grava proposta em `inbox/`; a pessoa aprova o que vira nota.** Mais lento, mas nada entra
   sem revisão.
2. **Coletor grava nota direto, com filtro automático.** Rápido, mas o filtro erra justamente nos casos
   de texto colado e assunto sensível.
3. **Coletor só gera relatório, sem gravar.** Seguro, mas o trabalho de passar para o vault fica manual.

## Decisão

Opção 1. Cada coletor chama só `propor_nota`, com a origem e o trecho. Coleta só o que a pessoa escreveu,
mascara link, e-mail e número antes de gravar, e guarda a marca da última coleta para não repetir.

## Consequências

- A caixa de entrada cresce; o bot Diário resume as propostas pendentes para revisão.
- Propostas recusadas vão para `inbox/_recusadas/`, nunca apagadas, para medir quanto cada coletor erra.
- Um coletor novo só entra com teste de amostra fictícia que prova que mensagem de terceiro não é gravada.
