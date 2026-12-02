---
slug: assistente-pessoal
nome: "Assistente pessoal"
porte: medio
estado: ativo
repositorio: https://github.com/HuggsF/second-brain-open
data: 2026-12-02
origem: Canvas de uma página do arc42
---
# HuggsOS — assistente pessoal

Uma instância pessoal do second-brain-open, usada como memória e regras de um assistente com vários
bots, operados por um painel de comunicação (OpenBot da nightly-labs). Esta ficha está na etapa de desenho: nada do que
ela descreve está construído, exceto o núcleo que ela reaproveita.

## O que é

Três camadas. O **cérebro** é o núcleo deste repositório, com um vault privado e um perfil privado
(ADR-008 do second-brain-open), servido por MCP. O **painel** é o OpenBot, onde moram os assistentes e onde
a pessoa conversa, aprova e acompanha. Os **coletores** trazem material de fora (mensagens próprias,
e-mail, commits, exportações) e só propõem notas; nada entra no vault sem revisão.

## Para quem

Uma pessoa só: a dona da instância. Não é produto para terceiros nem ferramenta de empresa.

## Onde está cada coisa

| Seção | Arquivo |
|---|---|
| Visão de negócio | [01-visao.md](01-visao.md) |
| Especificação | [02-especificacao.md](02-especificacao.md) |
| Arquitetura | [03-arquitetura.md](03-arquitetura.md) |
| Decisões | [04-decisoes/](04-decisoes/) |
| Prontidão | [05-prontidao.md](05-prontidao.md) |
| Auditorias | [06-auditorias/](06-auditorias/) |
| Processos | [08-processos/](08-processos/) |
| Privacidade | [09-privacidade.md](09-privacidade.md) |
| Plano por fases | [10-execucao.md](10-execucao.md) |

## Decisões em aberto

1. **Qual OpenBot.** Resolvida em 2026-12-02: o da nightly-labs, com as condições do ADR-002.
2. **Nome do painel.** Proposto: HuggsOS (alternativas citadas pela pessoa: HuggsWorkForce,
   AgentWorkForce, HuggsTeamWorks). "KOS" fica de fora por ser o nome de um sistema de outra organização.
3. **Onde roda.** Desktop Windows da pessoa ou um servidor próprio (VPS). Muda o canal móvel e o risco.
4. **Canal no celular.** O OpenBot escolhido tem app de iPhone que conecta ao modo servidor; depende da
   decisão 3.
