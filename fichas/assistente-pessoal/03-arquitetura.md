---
secao: 3
origem: C4 níveis 1 e 2; arc42 reduzido
aplica: sim
---
# Arquitetura

## Contexto

```mermaid
flowchart LR
  pessoa[Pessoa dona] -->|conversa, aprova| painel[Painel OpenBot]
  painel -->|MCP| cerebro[Cérebro: second-brain-open, instância privada]
  coletores[Coletores] -->|propor_nota| cerebro
  whatsapp[Instância local do WhatsApp] --> coletores
  git[Repositórios da pessoa] --> coletores
  export[Exportações manuais] --> coletores
  cerebro -->|cadeia de provedores do perfil| modelos[Provedores de modelo]
```

A pessoa só fala com o painel. O painel só toca a memória pelo servidor MCP do cérebro. Os coletores só
escrevem na caixa de entrada.

## Contêineres

| Contêiner | O que é | Onde roda | Dono do estado |
|---|---|---|---|
| Painel | OpenBot da nightly-labs, com um bot por assistente | VPS, loopback, publicado por Cloudflare Tunnel com Access (ADR-004) | conversas e espaços de trabalho dos bots |
| Servidor MCP do cérebro | `mcp_servers/` novo, sobre `core/retriever.py`, `core/broker.py`, `core/policy/` | VPS, loopback; de fora só com token de serviço do Access | nenhum; lê e escreve no vault |
| Vault privado | Markdown em `BRAIN_VAULT_DIR` | repositório git privado, clonado na VPS | notas, vagas, histórias, voz, decisões |
| Perfil privado | `BRAIN_PROFILES_DIR/<nome>/profile.yaml` | diretório privado | vocabulário, cadeia de provedores, orçamento |
| Índice | SQLite FTS5 (ADR-005 do second-brain-open) | `.runtime/` | derivado, reconstruível |
| Coletores | comandos do `cli.py` | VPS ou máquina da pessoa, agendados | marca da última coleta por fonte |
| Instância do WhatsApp | Evolution local do repositório `communications` | Docker local, 127.0.0.1 | mensagens no Postgres local |

## Estratégia

- **Duas barreiras.** No OpenBot, consentimento MCP em "Ask first" e agentes em "Workspace-only"
  (ADR-002); a política central do núcleo decide de novo cada chamada que chega ao cérebro. Uma falha
  numa barreira não abre a outra.
- **O vault continua a fonte** (ADR-001 do second-brain-open). Conversas do painel não são memória: o que
  importa vira proposta e, aprovado, vira nota.
- **Reaproveitar antes de construir.** O painel é de terceiros; o núcleo, a política, o orçamento, o
  rastreio, a triagem e as fichas já existem. O código novo é o servidor MCP, a caixa de entrada, a
  variável de perfil e os coletores.
- **Assistente propõe, pessoa decide.** Toda ação com efeito fora da máquina fica com a pessoa.

## Riscos

| Risco | Efeito | Mitigação |
|---|---|---|
| Painel de terceiros muda ou some | perde a interface | o cérebro não depende dele: MCP é padrão e o Nexus continua como reserva |
| Vazamento por skill ou ferramenta de terceiros | dados pessoais saem | nenhuma skill de registro público; ferramentas só do servidor MCP do cérebro |
| Painel exposto na rede | controle remoto dos bots | loopback, só Cloudflare Tunnel, login pelo Access |
| Dado de terceiros na memória | problema de privacidade | coletor só de mensagens próprias, teste com amostra fictícia |
| Custo de modelo | gasto sem controle | orçamento do perfil e recusa explícita quando estoura |
| Licença não comercial do OpenBot | uso comercial barrado | a instância é só pessoal (ADR-002) |
| Padrão sem aprovação do OpenBot | bot age sem pedir | "Ask first" e "Workspace-only" fixados; servidor MCP sem ferramenta de efeito externo |
