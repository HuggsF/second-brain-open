---
secao: 10
origem: Autoral
aplica: sim
---
# Execução por agente

## Custo por demanda

Fases 0, 1 e 3 são código local, testado sem chamada paga (cliente falso nos testes, como em
`tests.test_artefato_eval_cli` da base de origem). A fase 2 faz chamadas reais pelo painel, dentro do
orçamento do perfil privado.

## Trilha

Cada fase é uma branch, com testes antes do código no núcleo, e só é mesclada na `main` com a suíte
passando e a auditoria da fase escrita em `06-auditorias/`.

| Fase | Entrega | Critério de aceite | Depende de |
|---|---|---|---|
| 0 | `BRAIN_PROFILES_DIR` (ADR-008 do núcleo); perfil e vault privados criados fora do repositório | CA1 | nada |
| 1 | Servidor MCP do cérebro (`buscar`, `ler_nota`, `propor_nota`, `listar_propostas`) e caixa de entrada | CA2 | fase 0 |
| 2 | OpenBot na VPS com um agente lendo o vault pelo servidor MCP do cérebro; painel HuggsOS (a partir do Nexus) em `os.huggs.tech` com Access, lendo o estado do vault | CA3, CA4 | fase 1 |
| 3 | Coletor de mensagens próprias do WhatsApp e coletor de commits, só gerando propostas | CA5 | fase 1 |
| 4 | Bots Vagas e Growth; `registrar_vaga`; estado das vagas migrado do artefato para o vault; banco de histórias e perfil de voz como notas | CA6 | fases 2 e 3 |
| 5 | Bot Comunicação (resumo e rascunho, sem envio); canal no celular quando o painel tiver acesso móvel | CA4 | fase 4 |

## Classes de ferramenta

| Classe | Exemplos | Aprovação |
|---|---|---|
| Leitura do vault | `buscar`, `ler_nota`, `listar_propostas` | nenhuma |
| Escrita na caixa de entrada | `propor_nota` | nenhuma; a revisão é o portão |
| Escrita no vault | `registrar_vaga`, aprovação de proposta | da pessoa, no painel |
| Aprovação da triagem | `cli.py politica avaliar --aplicar` | da política, só no baixo risco (ADR-008); o resto, do mantenedor |
| Efeito fora da máquina | enviar, publicar, candidatar-se | não existe no servidor; fica com a pessoa |
