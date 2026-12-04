---
id: ADR-005
status: aceito
data: 2026-12-02
---
# Um cérebro, duas telas: OpenBot para conversa, HuggsOS como painel próprio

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

Opção 1, escolhida pela pessoa em 2026-12-02 e ajustada no mesmo dia para "um cérebro, duas telas".
Substitui o ADR-002.

- **OpenBot da nightly-labs = conversa.** Roda na VPS com o usuário de serviço `openbot`, usando as
  assinaturas da pessoa, com os apps de desktop e iPhone. Os agentes dele (CLIs como a do Claude Code)
  recebem o servidor MCP do cérebro na configuração do usuário `openbot`, e toda chamada passa pela
  política central. Ele não tem API documentada para outra interface, então não fica "por baixo" do
  painel.
- **HuggsOS = painel próprio.** React a partir do Nexus, em `os.huggs.tech` com Cloudflare Access
  (ADR-004). Mostra o estado guardado no vault (vagas, propostas, histórias, posts, custos, diário) e
  dispara rotinas do OpenBot por webhook; as respostas voltam pelo vault.
- **Agente por API só onde o painel precisar de conversa embutida**, por AG-UI, usando a cadeia de
  provedores do perfil privado (OpenRouter, com `zdr: true` e `data_collection: deny`) e o orçamento dele.

## Consequências

- A fase 2 começa provando que um agente do OpenBot lê o vault pelo servidor MCP do cérebro. Se não
  conectar, o painel continua, e a conversa passa para agentes por API.
- O OpenBot volta a ser instalado na VPS, com o usuário de serviço `openbot`, separado do usuário `hugo`.
- Gasto pago só nos agentes por API, limitado pelo orçamento do perfil; a conversa do OpenBot sai das
  assinaturas.
- Webhook do OpenBot só funciona com o servidor ligado, e é de mão única.
