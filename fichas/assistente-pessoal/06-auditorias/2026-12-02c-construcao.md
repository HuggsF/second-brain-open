---
etapa: construcao
data: 2026-12-02
veredito: ambar
criterio: "Fase 1: CA2 — servidor MCP do cérebro com cada ferramenta, a recusa pela política e o task_id opcional cobertos por teste"
evidencia: tests/test_cerebro_mcp.py
pendencia: "Túnel sem rota ainda; o servidor MCP não foi ligado ao OpenBot na VPS (fase 2)"
prazo: 2026-12-09
dono: mantenedor
---
# Auditoria de construção: fase 1

`mcp_servers/cerebro_mcp.py` expõe `buscar`, `ler_nota`, `propor_nota` e `listar_propostas`. Cada uma
chama o broker com a identidade fixa `agent:writer`; a política aprova leitura e a escrita local na caixa
de entrada (`propose_note` é `WRITE_LOCAL`) e recusa o resto (teste com `run_safe_command`).
`core/inbox.py` só cria arquivos em `inbox/<origem>/`, nunca sobrescreve e recusa origem, título ou corpo
inválidos. Os testes acharam um vazamento: o rastro do broker gravava o corpo da proposta inteiro; agora
`core.tools.CONTENT_ARGS` faz o broker guardar só o tamanho. Testes novos: 21
(`tests/test_inbox.py`, `tests/test_cerebro_mcp.py`); suíte completa: 1773 passaram.
