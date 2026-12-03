---
id: ADR-007
status: aceito
data: 2026-12-02
---
# Confirmação de demanda pelo Telegram, por um bot do próprio mantenedor

## Contexto

O ADR-006 levou o aviso de confirmação ao WhatsApp, pela Evolution API rodando na VPS. Antes da prova na
VPS, isso pedia Docker, Postgres e Redis só para o aviso, um número pareado por QR e uma API sem contrato
oficial. O WhatsApp continua como fonte do coletor de mensagens próprias (ADR-003); só o canal do aviso
está em jogo aqui.

## Opções consideradas

1. **Manter o WhatsApp pela Evolution.** Fica no aplicativo que ele mais abre, mas traz três contêineres,
   o pareamento e o risco de o número ser bloqueado por uso não oficial.
2. **Bot do Telegram pelo Bot API oficial.** Uma chamada HTTPS, nada para instalar na VPS e nada
   escutando; a mensagem só chega a quem iniciou conversa com o bot.
3. **E-mail.** Igual ao ADR-006: mais longe do celular no dia a dia.

## Decisão

Opção 2, decidida pelo mantenedor em 2026-12-02. Substitui o ADR-006 só no canal; o resto dele vale.

- Destinatário único: o id numérico do chat, lido de `HUGGSOS_TELEGRAM_CHAT`; nenhum código aceita outro.
- O token do bot fica num arquivo fora do repositório (`TELEGRAM_TOKEN_ARQUIVO`, dono `cerebro`, modo
  0600). Ele vai na URL do Bot API, então o log do httpx fica em WARNING e nenhuma mensagem de erro o repete.
- O endereço é fixo (`https://api.telegram.org`); texto só dos modelos de `core/avisos.py`, sem prévia do link.
- O link continua valendo uma vez e vencendo em 48 horas; a decisão continua no painel, atrás do Access.

## Consequências

- O id, o título cortado e a trilha passam pelos servidores do Telegram, que não tem criptografia ponta a
  ponta em chat de bot: título com dado sensível não deve ser escrito na demanda.
- Entrega no máximo uma vez por versão da triagem, como no ADR-006: conexão recusada repete no ciclo
  seguinte; resposta perdida não repete e vai para o log. Telegram respondendo sem `ok` conta como falha.
- Sai `infra/evolution/`; a VPS não precisa de Docker para esta fatia.
- Botões dentro do Telegram (callback) exigiriam webhook ou leitura de updates; ficam fora, como os botões
  nativos ficavam no ADR-006.
