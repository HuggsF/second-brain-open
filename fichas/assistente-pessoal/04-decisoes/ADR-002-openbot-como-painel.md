---
id: ADR-002
status: substituido
data: 2026-12-02
---
# OpenBot da nightly-labs como painel; o cérebro servido por MCP

## Contexto

Falta uma interface onde a pessoa converse com vários assistentes, aprove ações e veja o que cada um fez.
O núcleo já tem política, orçamento e rastreio, mas a interface dele (Nexus) mostra missões, não
conversas. Em novembro de 2026 surgiram painéis abertos de vários agentes. O OpenBot 1.0 da CopilotKit
(10/11/2026, licença MIT) traz bots com instruções e conversa persistente, ferramentas por MCP com
conexões por bot, permissões (permitir, pedir aprovação, negar), fronteiras checadas antes de cada ação e
auditoria exportável. Roda como app de desktop ou auto-hospedado em Docker, com qualquer provedor
compatível com a API da OpenAI.

## Opções consideradas

1. **OpenBot da CopilotKit como painel; o cérebro como servidor MCP.** Interface pronta, com aprovação e
   auditoria; o cérebro continua independente do painel.
2. **OpenBot da nightly-labs.** Usa as assinaturas que a pessoa já tem (Claude Code, Codex, Grok), roda
   como servidor sempre ligado e tem app de iPhone. A licença PolyForm Noncommercial não impede este uso,
   que é só pessoal (confirmado em 2026-12-02). O problema é o padrão de execução: depois do consentimento
   inicial, os agentes rodam com `danger-full-access` e `approvalPolicy: never`, e a página não descreve
   um jeito geral de adicionar servidores MCP (há consentimento de ferramenta MCP "Ask first" e modo
   "Workspace-only"). Usá-lo exigiria fixar esses dois controles e provar que o servidor MCP do cérebro
   conecta.
3. **OpenClaw.** Canais de mensagem prontos (WhatsApp, Telegram), mas tem vulnerabilidades críticas
   publicadas em 2026 e um registro de skills que sofreu campanha de malware.
4. **Construir o painel no Nexus.** Controle total, mas é construir de novo o que o painel de terceiros
   já entrega.

## Decisão

Opção 2, escolhida pela pessoa em 2026-12-02: o OpenBot da nightly-labs, com três condições.

1. O consentimento de ferramenta MCP fica em "Ask first", e os agentes em "Workspace-only". A execução
   com `danger-full-access` e `approvalPolicy: never` não é usada.
2. Os bots usam só as ferramentas do servidor MCP do cérebro; nenhuma skill de terceiros é instalada sem
   leitura do código.
3. A fase 2 começa provando que o servidor MCP do cérebro conecta no OpenBot. Se não conectar, este ADR é
   substituído antes de qualquer bot ser configurado, e a opção 1 volta a ser avaliada.

## Consequências

- O cérebro não importa nada do painel. Trocar de painel é trocar o cliente MCP.
- Como o painel não pede aprovação por ação por padrão, a política central do núcleo é a barreira que
  vale para tudo que toca o vault; as condições 1 e 2 são a segunda barreira.
- Os bots usam as assinaturas que a pessoa já tem; o orçamento do perfil só cobre o que passar pela cadeia
  de provedores do núcleo.
- O app de iPhone e o modo servidor reabrem a decisão de onde o painel roda (ficha.md).
- A licença não comercial vale enquanto o uso for só pessoal.

Substituído pelo ADR-005 em 2026-12-02: a pessoa quer uma interface própria.
