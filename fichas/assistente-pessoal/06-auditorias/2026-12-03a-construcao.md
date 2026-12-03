---
etapa: construcao
data: 2026-12-03
veredito: ambar
criterio: "Fase 7, coletores de mensagens e commits e detector de recorrência; pelo menos 50% das sugestões marcadas como úteis"
evidencia: tests/test_coletores.py
pendencia: "Responder as sugestões do coletor na Caixa de entrada por um mês e rodar cli.py coletor utilidade no VPS (mínimo 50%)"
prazo: 2027-01-03
dono: mantenedor
---
# Auditoria de construção: coletores e sugestões por recorrência

O handoff pedia o WhatsApp pela Evolution local como coletor de mensagens. Foi substituído pelo Telegram por dois motivos:
- o mantenedor já tinha trocado o canal de WhatsApp para Telegram (ADR-007);
- a VPS não tem Evolution nem Docker.

## Coletores (`core/coletores.py`)

**Telegram:**
- Lê pelo Bot API (`getUpdates`) só o texto que o mantenedor escreveu ao bot. Ficam fora outro chat, outro membro, mensagem encaminhada e comando.
- O offset só anda depois de gravar.
- Depois de 6 dias sem updates, volta a pedir sem offset. O Bot API sorteia o próximo id depois de uma semana, e um offset velho apagaria as mensagens.

**Commits:** lê os assuntos dos commits dos repositórios de `HUGGSOS_REPOS`, sem shell.

**Guarda:**
- O texto fica na tabela `coletas` por 30 dias, nunca em `eventos`.
- O par (fonte, id externo) é único, então coletar de novo não duplica.

## Detector (`core/recorrencia.py`)

- Um termo em 3 dias distintos (Brasília) dentro de 14 vira proposta no inbox, com origem `coletor`.
- No máximo 3 propostas por rodada.
- Um termo não é proposto de novo por 30 dias, nem enquanto a proposta anterior estiver sem resposta.
- Links, e-mails, prefixos de commit e palavras comuns de conversa ficam fora.

## Utilidade

`coletor utilidade` calcula aprovadas sobre respondidas, lendo a pasta de cada proposta:
- aprovada é a que saiu do inbox, mesmo que o status mude depois;
- recusada é a que está em `inbox/_recusadas`;
- `.trash` e `.obsidian` não contam.

## Testes e revisão

`tests/test_coletores.py` tem 15 testes. A suíte completa passou com 1936 testes.

Uma revisão independente rejeitou a primeira versão. Os achados foram corrigidos em `550d42c` e cobertos por teste:
- **Offset travado depois de uma semana sem updates:** as mensagens seriam apagadas sem aviso.
- **`update_id` como id externo:** um id sorteado repetido descartaria uma mensagem nova.
- **Texto de terceiros:** um membro de grupo ou uma mensagem encaminhada entrava na coleta.
- **Lixo no detector:** links e palavras como "quero" e "amanha" viravam propostas.
- **Proposta repetida:** um termo era proposto de novo com a anterior ainda pendente.
- **Contagem da utilidade:** contava a lixeira do Obsidian e perdia nota aprovada cujo status mudou.
- **Formato inesperado do Telegram:** uma resposta estranha virava traceback.
- **Script de deploy:** faltava uma barra de continuação.

## No VPS, em 2026-12-03 (UTC)

- O mantenedor autorizou o deploy aprovando o pedido 8 pelo Telegram.
- `atualizar-painel.sh` publicou `feat/coletores` (`550d42c`) com o backup `demands-20261203T030638Z.db`. Os serviços voltaram `active`, e o openbot segue sem alcançar o socket.
- `huggsos-coletor.timer` foi instalado, com o primeiro disparo às 03:15 UTC e depois de hora em hora.
- `coletor rodar`, executado como `cerebro` com o ambiente da unit:
  - Telegram consultado sem erro, com 0 mensagens novas (o mantenedor ainda não escreveu ao bot);
  - 49 commits do app coletados, cobrindo 2 dias;
  - 0 sugestões, porque ainda não há 3 dias distintos.
- `coletor utilidade` saiu com código 2: ainda não há nenhuma sugestão respondida.

## Pendências

- O veredito é âmbar porque o portão de 50% é medido com sugestões reais respondidas ao longo de um mês.
- A coleta de uma mensagem real pelo Telegram só acontece quando o mantenedor escrever ao bot. Até lá ela está provada só em teste.
- O mantenedor deve evitar mandar ao bot o que não quer guardado por 30 dias. O texto fica no banco do VPS, e trechos curtos entram na proposta, no vault.
