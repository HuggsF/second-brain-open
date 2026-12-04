---
etapa: construcao
data: 2026-12-03
veredito: verde
criterio: "Mensagem do mantenedor ao bot no Telegram vai ao agente do OpenBot e a resposta volta sem pedir ok, só quando faz sentido e sem repetir a anterior"
evidencia: tests/test_ponte.py
---
# Auditoria de construção: ponte Telegram → OpenBot

O mantenedor pediu, em 2026-12-03, que o que ele escreve ao bot vá ao agente do OpenBot e que a resposta volte. Pediu também que:
- a ferramenta de comunicação não peça ok;
- toda resposta seja conferida contra a anterior, para não repetir.

## Como ficou

- **`huggsos-ponte` (usuário `cerebro`):**
  - É o único leitor de `getUpdates` quando a ponte existe. O coletor de hora em hora passa a rodar com `--sem-telegram`.
  - Cada mensagem passa por duas fases: `enviar` uma vez, com a chave `tg-<chat>-<mensagem>`, e depois `consultar` a entrega a cada volta.
  - A resposta sai pela outbox (`texto.telegram`), uma vez, como resposta à mensagem dele.
- **Relay `huggsos-openbot@` (usuário `openbot`):**
  - É ativado por socket Unix (`/run/huggsos-openbot/relay.sock`, dono `root`, grupo `cerebro`, modo `0660`).
  - Lê a URL e o token da automação do OpenBot e fala só com o loopback.
  - O token nunca sai do usuário `openbot`, e o relay o tira de qualquer resposta.
- **Validação antes de sair:**
  - Não saem: resposta vazia, eco da mensagem, eco do pedido, ou resposta igual à última enviada.
  - A comparação ignora caixa e espaços, e a "anterior" é a última posta na fila, pela ordem da fila.
  - Falha, vez do agente encerrada e prazo de 24h viram um aviso curto.

## Revisão

Uma revisão independente rejeitou a primeira versão. Correções em `95322c3`:
- **Agente esperando uma pessoa:** a resposta se perdia. Agora a ponte só consulta a entrega, sem reenviar.
- **Coletor:** `--sem-telegram` agora só vale com a ponte instalada.
- **Ordem da "anterior":** era pelo relógio. Agora segue a ordem da fila (`seq`).
- **Socket:** passou a ser do `root` e é reiniciado a cada deploy.
- **Relay:** URL com `@` e `https` é recusada, e o token sai das respostas.

## Bloqueio e como foi resolvido

- O OpenBot só cria a pasta `automation`, com a URL e o token, quando o agente tem Scripts locais ligado.
- O app do servidor recusa a mudança vinda de um cliente remoto (`automationLocalOnly`). Por isso os pedidos 17 a 19 foram aprovados sem efeito.
- A janela local, no Xvfb, não desenha conteúdo: deu um print bege uniforme mesmo exibida, e a janela foi devolvida ao estado oculto.
- O caminho que funcionou foi o OpenBot web (`openbot.run/app`), na sessão do mantenedor no Chrome: Configurações do agente Diário → Permissões → Scripts locais. A pasta `automation` apareceu às 04:34.

## Prova no VPS, em 2026-12-03 (UTC)

| Mensagem | Estado | Saída |
|---|---|---|
| 31 "Oi" (antes de ligar) | falhou, depois recolocada na fila | aviso de falha; depois a resposta "Oi, Hugo! Tudo bem?…" |
| 33 "Oi" (antes de ligar) | falhou | aviso de falha |
| 35 "Oi" | enviada | "Oi, Hugo! Sou o Diário…" |
| 37 "O oi funcionou entao?" | enviada | "Sim, funcionou!…" |
| 40 pedido de `/goal` ao Claude | enviada | o agente recusa: o perfil do Diário só busca e propõe notas |
| 42 pedido de rotear para outros agentes | enviada | o agente recusa e oferece uma proposta de nota |

- Todas as entregas da outbox `ponte:*` ficaram `entregue`, com `responder_a` igual à mensagem dele.
- Nenhuma passou por pedido de ok.

## Repetição

Até aqui nenhuma resposta real repetiu a anterior. A regra foi exercida no código e no estado de produção, numa cópia do banco feita pela API de backup do SQLite:
- a mesma resposta da última enviada ficou `repetida`;
- a mesma resposta em maiúsculas e com espaços também ficou `repetida`;
- uma resposta diferente ficou `enviada`;
- só a diferente entrou na outbox.

## Testes

- `tests/test_ponte.py`: 12 testes, mais 2 de socket que não rodam no Windows.
- `tests/test_openbot_relay.py`: 6 testes.
- Suíte completa: 1961 testes passaram.

## Fica para depois

- O agente Diário tem só o perfil de notas. Para pedidos de outro tipo, como rotear para outro agente ou para uma sessão do Claude Code, falta escolher o agente por mensagem. Isso fica para uma demanda nova.
- O prazo de 24h e o aviso de falha não foram vistos em uso real. Só os testes os cobrem.
