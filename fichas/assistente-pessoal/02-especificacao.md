---
secao: 2
origem: Passo de especificação do spec-driven development
aplica: sim
---
# Especificação

## Requisitos

**R1. Instância privada.** O núcleo roda com `BRAIN_VAULT_DIR` e `BRAIN_PROFILES_DIR` apontando para um
diretório privado (ADR-008 do second-brain-open). Nada do perfil nem do vault pessoal entra neste
repositório.

**R2. Servidor MCP do cérebro.** Um servidor novo em `mcp_servers/` expõe, no mínimo:

| Ferramenta | Faz | Classe |
|---|---|---|
| `buscar` | trechos do vault para uma pergunta, com fonte | leitura |
| `ler_nota` | uma nota pelo caminho | leitura |
| `propor_nota` | grava uma nota em `inbox/` com `status: proposta` | escrita na caixa de entrada |
| `listar_propostas` | propostas pendentes, por origem | leitura |
| `registrar_vaga` | cria ou atualiza a nota de uma vaga (estado, fonte, data) | escrita no vault |

Toda ferramenta aceita `task_id` opcional, passa pelo broker e pela política central (ADR-003 do
second-brain-open) e grava rastreio com campos sensíveis mascarados. Nenhuma ferramenta envia mensagem,
publica ou chama serviço externo.

**R3. Caixa de entrada.** Proposta é uma nota em `inbox/<origem>/` com `status: proposta`, `origem`,
`coletado_em` e o trecho de origem. Aprovar move para o lugar definitivo com `status: ativo`; recusar
move para `inbox/_recusadas/`. Nada é apagado.

**R4. Painel.** O HuggsOS é servido pelo backend em loopback e publicado só pelo Cloudflare Tunnel, com
login do Cloudflare Access. Cada assistente é um endpoint AG-UI com instruções versionadas no diretório
privado e só com as ferramentas do servidor MCP do cérebro (ADR-005). As telas, o propósito de cada uma e o roadmap estão em `docs/painel/` (ADR-010).

**R5. Assistentes.**
- **Huggs Central** (antes Diário): chat padrão do Telegram; registra decisões e notas do dia como propostas, responde "o que decidi sobre X", abre demandas e diz o estado delas (ADR-009).
- **Vagas:** mantém o estado de cada vaga no vault (encontrada, triada, candidatura, entrevista,
  encerrada), monta a triagem e pede o currículo sob medida; não se candidata.
- **Growth:** rascunha posts a partir do banco de histórias e do perfil de voz; não publica.
- **Comunicação:** resume o que chegou e rascunha respostas; não envia.

**R6. Coletores.** Cada coletor é um comando do `cli.py` que roda sob demanda ou agendado e só chama
`propor_nota`. Primeiros coletores: mensagens próprias do WhatsApp (instância local, só `fromMe`, texto,
máscara de link, e-mail e número), commits próprios dos repositórios da pessoa e exportação manual do
LinkedIn. Cada coletor recusa rodar contra um destino que não seja local quando a fonte for local.

**R7. Custo.** Os bots que geram texto usam a cadeia de provedores do perfil privado, com orçamento diário
e mensal; com orçamento estourado, a resposta é recusada com motivo (comportamento atual do núcleo).

## Critérios de aceite

- **CA1.** Com as duas variáveis apontando para um diretório temporário, `cli.py status` lê o perfil e o
  vault de lá; `git status` do repositório continua limpo.
- **CA2.** Os testes do servidor MCP cobrem cada ferramenta, a recusa pela política e o `task_id` opcional.
- **CA3.** No painel, o bot Huggs Central responde a uma pergunta com a fonte da nota e grava uma proposta que
  aparece em `listar_propostas`.
- **CA4.** Um pedido ao bot Comunicação para enviar uma mensagem termina em rascunho, nunca em envio.
- **CA5.** O coletor do WhatsApp roda contra a instância local, grava só propostas e não grava nenhuma
  mensagem recebida de terceiros (teste com amostra fictícia).
- **CA6.** O estado das vagas sai do artefato atual e passa a ser lido do vault pelo bot Vagas.
- **CA7.** A auditoria de cada fase registra o veredito em `06-auditorias/`.
