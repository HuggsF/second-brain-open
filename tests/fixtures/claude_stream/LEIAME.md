# Fixtures do `claude -p --output-format stream-json`

Saída real do Claude Code, gravada por `scripts/capturar_protocolo_claude.py` (uma linha JSON por evento).

- Versão: Claude Code 2.1.336
- Data da captura: 2026-12-04
- Comando base (cwd: diretório temporário vazio, sem `ANTHROPIC_API_KEY`, a assinatura responde):
  `claude -p "<msg>" --output-format stream-json --verbose --permission-mode default --max-turns 2 --setting-sources project --strict-mcp-config --disable-slash-commands`
  mais `--session-id <uuid>` na primeira mensagem e `--resume <uuid>` na seguinte.
- Marcadores: `<SESSAO>` (id da sessão), `<UUID>` (demais UUIDs, como o `uuid` de cada linha), `<WORKTREE>`
  (diretório temporário), `<CAMINHO_USUARIO>` e `<USUARIO>`.

## Arquivos

- `conversa_simples.jsonl`: "responda só OK".
- `retomada.jsonl`: segunda mensagem na mesma sessão, com `--resume`. O `session_id` é o mesmo.
- `ferramenta_negada.jsonl`: pedido de `touch teste.txt` pelo Bash, sem regra que libere.

## Tipos de linha vistos

- `system/init` (primeira linha): `cwd`, `session_id`, `tools`, `model`, `permissionMode`, `claude_code_version`...
- `assistant`: `message.content` com blocos `text`, `tool_use` ou `thinking`.
- `rate_limit_event` (uma por turno): `rate_limit_info.status` (`allowed`), `rateLimitType` (`five_hour`),
  `resetsAt` e `unifiedWindows` com `utilization` por janela (`five_hour`, `seven_day`).
- `user`: `message.content` com `tool_result` (só quando houve ferramenta).
- `result/success` (última linha): `is_error`, `result` (texto final), `total_cost_usd`, `num_turns`,
  `permission_denials`, `terminal_reason`, `usage`, `modelUsage`.

Sem `--setting-sources project`, a CLI também emite `system/hook_*`, `system/ui_*`, `system/post_turn_summary`,
`system/task_summary`, e o resultado não é a última linha. Não fazem parte do protocolo aqui.

## Como a recusa da ferramenta apareceu

`ls` simples é aceito sozinho em `default` (comando só de leitura, `permission_decision: accept`), então o cenário
usa `touch`, que cria arquivo. A recusa é uma linha `user` com `tool_result` de `is_error: true`
("... needs approval ..."), `tool_result_meta[].permission_decision.decision = "reject"` e `non_execution_kind`
`user-rejected`. A sessão não para: o modelo lê a recusa e responde, e o `result` ainda é `success`.
O pedido recusado fica em `result.permission_denials` (`tool_name`, `tool_use_id`, `tool_input`).

## Limite de uso e `api_retry`

- `system/api_retry`: não observado.
- Limite de uso atingido: não observado. O `rate_limit_event` com `status: allowed` aparece em toda chamada;
  o formato com `status` diferente de `allowed` não foi capturado.
