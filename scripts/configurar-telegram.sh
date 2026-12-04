#!/usr/bin/env bash
# Configura o aviso do despachante pelo bot do Telegram (ADR-007 da ficha assistente-pessoal).
#
#   sudo bash configurar-telegram.sh [--link-base https://os.huggs.tech]
#
# Pede o token sem eco, grava em $RUNTIME/telegram-token (cerebro, 0600), descobre o id do chat pela
# mensagem que a pessoa manda ao bot, grava $RUNTIME/despachante.env e manda um aviso de teste pelo mesmo
# código do despachante. O token nunca vai para a tela, para argumento de processo nem para log.
set -euo pipefail

LINK_BASE="https://os.huggs.tech"
if [ "${1:-}" = "--link-base" ]; then LINK_BASE="${2:-}"; fi
case "$LINK_BASE" in https://*) ;; *) echo "o link tem de começar com https://" >&2; exit 2 ;; esac

RUNTIME=/srv/huggsos/runtime
APP=/srv/huggsos/app
DONO=cerebro
TOKEN_ARQ=$RUNTIME/telegram-token
ENV_ARQ=$RUNTIME/despachante.env

[ "$(id -u)" -eq 0 ] || { echo "rode com sudo" >&2; exit 1; }

read -rsp "Token do bot (não aparece na tela): " token; echo
[[ "$token" =~ ^[0-9]{1,20}:[A-Za-z0-9_-]{30,64}$ ]] || { echo "isso não parece um token de bot" >&2; exit 1; }

echo "Agora mande qualquer mensagem ao seu bot no Telegram e tecle Enter aqui."
read -r _
# curl lê a URL da entrada padrão (-K -): o token não aparece no ps
chat=$(printf 'url = "https://api.telegram.org/bot%s/getUpdates"\n' "$token" \
  | curl -fsS --max-time 20 -K - \
  | python3 -c 'import json, sys
r = json.load(sys.stdin).get("result", [])
ids = [u["message"]["chat"]["id"] for u in r if u.get("message", {}).get("chat", {}).get("type") == "private"]
print(ids[-1] if ids else "")') || { echo "o Telegram recusou o token ou não respondeu" >&2; exit 1; }
if [ -z "$chat" ]; then
  # outro programa lendo o mesmo bot (webhook ou getUpdates) engole as mensagens antes daqui
  gancho=$(printf 'url = "https://api.telegram.org/bot%s/getWebhookInfo"\n' "$token" \
    | curl -fsS --max-time 20 -K - | python3 -c 'import json, sys; print(json.load(sys.stdin)["result"].get("url") or "")' || true)
  [ -n "$gancho" ] && echo "aviso: este bot entrega as mensagens para um webhook de outro programa; use um bot só do HuggsOS"
  echo "Nenhuma mensagem ao bot encontrada."
  read -rp "Digite o id numérico do seu usuário no Telegram (ou Enter para sair): " chat
  [[ "$chat" =~ ^-?[0-9]{1,20}$ ]] || { echo "sem id do chat; nada foi gravado" >&2; exit 1; }
fi

install -o "$DONO" -g "$DONO" -m 600 /dev/null "$TOKEN_ARQ"
printf '%s\n' "$token" > "$TOKEN_ARQ"
unset token
install -o "$DONO" -g "$DONO" -m 640 /dev/null "$ENV_ARQ"
printf 'HUGGSOS_LINK_BASE=%s\nHUGGSOS_TELEGRAM_CHAT=%s\nTELEGRAM_TOKEN_ARQUIVO=%s\n' \
  "$LINK_BASE" "$chat" "$TOKEN_ARQ" > "$ENV_ARQ"
echo "gravados: $TOKEN_ARQ (0600) e $ENV_ARQ"

echo "mandando um aviso de teste pelo código do despachante..."
if ! sudo -u "$DONO" env -i PATH=/usr/bin:/bin HOME="$RUNTIME"   HUGGSOS_TELEGRAM_CHAT="$chat" TELEGRAM_TOKEN_ARQUIVO="$TOKEN_ARQ"   bash -c "cd '$APP' && .venv/bin/python -c 'from core import avisos; avisos.enviar(\"HuggsOS: aviso de teste do despachante.\")'"; then
  echo "o teste não saiu. Com 403, abra o bot no Telegram, toque em Iniciar e rode de novo." >&2
  exit 1
fi
echo "ok: o teste saiu. Rode o atualizar-painel.sh para instalar o despachante."
