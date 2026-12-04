---
etapa: construcao
data: 2026-12-02
veredito: verde
criterio: "Fatia 1 do fluxo automático: triagem pendente vira aviso no Telegram com link de uso único, e a aprovação pelo link move a demanda de fase"
evidencia: core/despachante.py
---
# Auditoria de construção: confirmação pelo Telegram

A triagem gravada pendente gera o evento `artefato.entregue`. O despachante lê os eventos novos, grava o
pedido de confirmação (só o hash do código, válido por 48 horas) e manda ao mantenedor, pelo bot do
Telegram (ADR-007), o texto fixo com o link `/confirmar/<código>`. A página do link mostra a triagem, a
trilha e o caminho; aprovar grava a resposta, o evento `confirmacao.respondida` e, se o portão deixa, a
passagem de entrada para spike com o ator `painel:hugo`. O canal começou no WhatsApp (ADR-006) e passou ao
Telegram antes da prova: sem Evolution, sem Docker e sem pareamento por QR.

Antes da VPS: suíte Python inteira, testes de front e build passaram; a página foi aberta no navegador em
tamanho de celular com dados fictícios, a aprovação moveu a demanda para spike e o link reaberto mostrou
"Este link já foi usado ou venceu".

Na VPS, em 2026-12-02 (horários em UTC do dia 3):

- `os.huggs.tech` foi publicado pelo túnel `huggsos` para o socket do painel, atrás de uma aplicação do
  Access com política que libera só o e-mail do mantenedor. De fora, a página e `/api/demandas` respondem
  302 para o login do Access.
- O token do bot ficou em `/srv/huggsos/runtime/telegram-token` (dono `cerebro`, 0600), gravado por
  `scripts/configurar-telegram.sh` sem passar pela tela; o aviso de teste saiu pelo mesmo código do
  despachante. O bot é só do HuggsOS: um bot antigo, ligado a um OpenClaw de fora da VPS, foi descartado.
- `scripts/atualizar-painel.sh` instalou `huggsos-despachante`; painel, cérebro e despachante `active`, e o
  usuário `openbot` continua recusado no socket.
- A triagem real de DEM-004 (rota `os.huggs.tech` com Access), trilha sugerida operacional, foi gravada
  pelo `cli.py` às 01:27:42. O banco registrou, em ordem: `artefato.entregue` (cli), `confirmacao.pedida`
  (despachante, 01:27:53), `confirmacao.respondida` com `aprovada` (painel:hugo, 01:31:06) e `fase.mudou`
  de intake para spike (painel:hugo, 01:31:06). A triagem ficou com trilha operacional, aprovada pelo
  mantenedor, e a demanda está em spike. A aprovação foi feita pelo mantenedor no celular, pelo link que
  chegou no Telegram.

Fica para depois: a devolução não invalida outros links abertos da mesma demanda; a página não tem botão
de cancelar; a triagem gerada pelo modelo (`gerar-artefatos`) ainda não registra evento.
