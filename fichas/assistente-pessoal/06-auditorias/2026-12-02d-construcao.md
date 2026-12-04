---
etapa: construcao
data: 2026-12-02
veredito: ambar
criterio: "Fase 2, primeira metade: um agente do OpenBot lê o vault e propõe nota só pelo servidor MCP do cérebro"
evidencia: mcp_servers/cerebro_mcp.py
pendencia: "Painel HuggsOS em os.huggs.tech com Access; CA4 (pedido de envio vira rascunho) ainda não testado"
prazo: 2026-12-16
dono: mantenedor
---
# Auditoria de construção: fase 2, OpenBot ligado ao cérebro

Na VPS, o cérebro roda como serviço `cerebro-mcp`, com o usuário de sistema `cerebro`, dono do vault em
`/srv/huggsos`, e escuta só em `127.0.0.1:8765`. O usuário `openbot` não lê o vault (conferido com
`test -r`). O OpenBot não usa o `.claude.json` do usuário dele: os servidores MCP dos agentes são
cadastrados em Loja > Apps > Adicionar personalizado. Cadastrado como Streamable HTTP em
`http://127.0.0.1:8765/mcp`, o teste da tela mostrou "Conectado · 4 ferramentas".

Teste com o agente Diário (Claude Haiku 5.5): `buscar` achou a decisão do dia e citou
`daily/2026-12-02.md`; `propor_nota` criou a proposta em `inbox/openbot/` com status `proposta`.

Os conectores do claude.ai da pessoa foram desligados no Claude Code do usuário `openbot`
(`disableClaudeAiConnectors: true`), para nenhum agente usar Gmail, Drive ou a memória de outra pessoa.
