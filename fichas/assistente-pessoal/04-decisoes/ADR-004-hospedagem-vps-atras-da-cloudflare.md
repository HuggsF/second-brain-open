---
id: ADR-004
status: aceito
data: 2026-12-02
---
# Hospedagem: servidor próprio atrás da Cloudflare (Tunnel e Access)

## Contexto

A pessoa quer o painel num servidor dela, de preferência com a Cloudflare. Já existe um precedente
próximo: um servidor de memória para outra pessoa, publicado em Cloudflare Workers com banco D1, com
token fixo e cadastrado como conector personalizado no Claude. Ele funciona porque é só um servidor MCP
pequeno, sem processo longo e sem estado em disco.

O HuggsOS é diferente em duas peças:

- **Painel.** O OpenBot da nightly-labs roda como serviço Linux (Ubuntu com systemd), imagem Docker ou
  AWS ECS, guarda espaços de trabalho e conversas em disco e executa as CLIs dos provedores (Claude Code,
  Codex, Grok). Isso não cabe num Worker.
- **Cérebro.** O núcleo é Python, com vault em arquivos Markdown e índice SQLite FTS5 (ADR-001 e ADR-005
  do second-brain-open).

## Opções consideradas

| # | Opção | Nota | A favor | Contra |
|---|---|---|---|---|
| 1 | VPS própria com painel e cérebro, publicada só por Cloudflare Tunnel e protegida por Cloudflare Access | 9 | Nenhuma porta aberta; código do cérebro sem reescrita; disco persistente para o OpenBot; Access na frente de tudo | Uma máquina Linux para manter (atualização, cópia) |
| 2 | Painel na VPS (opção 1) e cérebro reescrito em Workers + D1, como o servidor de memória da outra pessoa | 6 | Cérebro sempre no ar sem máquina; padrão já provado | Reescrever o núcleo em TypeScript; o vault deixa de ser arquivo e vira banco (contraria o ADR-001 do núcleo) |
| 3 | Tudo em Cloudflare Containers | 4 | Sem máquina para administrar | Contêiner escala a zero e o OpenBot precisa de disco e processo contínuos; custo por uso sem teto claro |
| 4 | Painel no desktop Windows, cérebro em Workers + D1 | 3 | Nada para hospedar além do Worker | Painel só com o computador ligado; app de iPhone sem servidor sempre ligado |

## Decisão

Opção 1, confirmada pela pessoa em 2026-12-02. A VPS é uma KVM 2 da Hostinger (2 vCPUs, 8 GB, 100 GB) com
Ubuntu 26.04 LTS, contratada no data center de Boston (EUA); a troca para São Paulo ficou em aberto.

- Na VPS rodam o OpenBot em modo servidor, o cérebro (núcleo + servidor MCP) e o vault, que é um
  repositório git privado clonado lá.
- O `cloudflared` publica o painel num subdomínio. Nenhuma porta de entrada é aberta, e o painel e o
  cérebro só escutam em loopback.
- O Cloudflare Access exige login para o painel (navegador e app) e um token de serviço para o cérebro,
  quando um cliente de fora (por exemplo, um conector do Claude) precisar dele.
- O OpenBot fala com o cérebro em loopback, sem passar pela Cloudflare.

## Consequências

- O que deu certo no servidor de memória da outra pessoa é reaproveitado: token como segredo, nunca no
  código; servidor que recusa dado pessoal de terceiros; teste do conector antes de qualquer dado real.
- A VPS entra na prontidão (máquinas, monitoramento, backup do vault por `git push` agendado).
- Falta confirmar na fase 2 que o conector personalizado do Claude aceita os cabeçalhos do token de
  serviço do Access. Se não aceitar, o cérebro também recebe um token fixo próprio, verificado no servidor.
- O ADR-005 trocou o OpenBot pelo painel próprio; a hospedagem não muda.
- Se a VPS for desligada, o painel e o cérebro param juntos. O vault continua no repositório privado.
