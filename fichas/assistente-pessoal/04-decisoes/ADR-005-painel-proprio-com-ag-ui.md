---
id: ADR-005
status: aceito
data: 2026-12-02
---
# Painel próprio (HuggsOS) falando com os agentes por AG-UI

## Contexto

O ADR-002 escolheu o OpenBot da nightly-labs como painel. Na instalação, a pessoa deixou claro que quer
uma interface visual dela, e não a de um produto de terceiros. A documentação do OpenBot da nightly-labs
só descreve os apps dele (desktop, iPhone, `openbot.run/app`) e um socket local de linha de comando em
`/run/openbot/control.sock`; não documenta uma API para outra interface.

O AG-UI é um protocolo aberto (licença MIT) de eventos entre agente e interface: streaming de texto,
chamadas de ferramenta, estado compartilhado e pontos de aprovação humana. Tem integração com o Claude
Agent SDK, e a CopilotKit oferece componentes React feitos para ele.

## Opções consideradas

1. **Painel próprio em React, falando AG-UI com agentes do Claude Agent SDK servidos pelo backend.** A
   interface é da pessoa; trocar de agente ou de modelo não muda a interface.
2. **Painel próprio por cima do OpenBot da nightly-labs.** Mantém o ADR-002, mas depende de uma API que não
   está documentada.
3. **Painel próprio rodando os agentes direto, sem protocolo.** Menos peças, mas cada tela vira um formato
   de mensagem inventado aqui.

## Decisão

Opção 1, escolhida pela pessoa em 2026-12-02. Substitui o ADR-002.

- O painel nasce do Nexus (`nexus/`, React + Vite) e usa componentes da CopilotKit onde couber.
- Cada assistente (Diário, Vagas, Growth, Comunicação) é um endpoint AG-UI no backend, em loopback.
- As ferramentas dos agentes são as do servidor MCP do cérebro, passando pelo broker e pela política.
- O painel sai pelo Cloudflare Tunnel em `os.huggs.tech`, com login do Cloudflare Access (ADR-004).

## Consequências

- O OpenBot da nightly-labs não é instalado na VPS.
- O Claude Agent SDK é cobrado por uso da API, não pelas assinaturas da pessoa: o orçamento do perfil
  privado passa a valer também para os agentes.
- O app de iPhone do OpenBot sai do plano; o celular usa o próprio painel pelo navegador.
- A fase 2 passa a ser "painel HuggsOS com o assistente Diário por AG-UI".
