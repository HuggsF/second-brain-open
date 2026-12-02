---
id: ADR-002
status: proposto
data: 2026-12-02
---
# OpenBot como painel e casa dos assistentes; o cérebro servido por MCP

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

Opção 1, condicionada à confirmação da pessoa de que este é o OpenBot que ela quer (há dois projetos com o
mesmo nome). O OpenBot roda em loopback com autenticação; os bots usam só as ferramentas do servidor MCP do
cérebro; nenhuma skill de registro público é instalada.

## Consequências

- O cérebro não importa nada do painel. Trocar de painel é trocar o cliente MCP.
- Há duas barreiras: as permissões do OpenBot e a política central do núcleo.
- A auditoria do OpenBot e o rastreio do núcleo são registros separados; a conciliação dos dois fica para
  uma auditoria da fase 2.
- Se a escolha for a opção 2, este ADR é substituído antes da fase 2.
