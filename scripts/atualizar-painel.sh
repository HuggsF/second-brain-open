#!/usr/bin/env bash
# Instala ou atualiza o painel HuggsOS na VPS e confere o resultado.
#
#   sudo bash atualizar-painel.sh [--ramo main] [--dist /home/hugo/painel-dist.tgz]
#
# Roda como root. Tudo do app roda como o usuário `cerebro` (sem login). Nada escuta em rede: o painel
# usa o socket Unix /run/huggsos/painel.sock, numa pasta 0750 do cerebro; o cérebro segue em 127.0.0.1.
# A VPS não tem Node: o front vem compilado pelo CI (release painel-<árvore de painel/> do GitHub), conferido
# pelo sha256. --dist troca isso por um tar.gz local da pasta painel/dist.
set -euo pipefail

RAMO="main"
DIST=""
while [ $# -gt 0 ]; do
  case "$1" in
    --ramo) RAMO="$2"; shift 2 ;;
    --dist) DIST="$2"; shift 2 ;;
    *) echo "opção desconhecida: $1" >&2; exit 2 ;;
  esac
done

BASE=/srv/huggsos
APP=$BASE/app
VENV=$APP/.venv
FICHAS=$BASE/fichas
RUNTIME=$BASE/runtime
BANCO=$RUNTIME/demands.db
SOQUETE=/run/huggsos/painel.sock
DONO=cerebro
ARTEFATOS=$RUNTIME/artefatos
PAPEIS=$RUNTIME/papeis.yaml
# Identidade pelo Cloudflare Access: arquivo do mantenedor na VPS (cerebro:cerebro, 0640) com
# HUGGSOS_ACCESS_EQUIPE=<dominio-do-time>.cloudflareaccess.com e HUGGSOS_ACCESS_AUD=<audiência da aplicação>.
# Sem os dois o painel não é instalado: sem identidade validada ele recusaria tudo.
PAINEL_ENV=$RUNTIME/painel.env

[ "$(id -u)" -eq 0 ] || { echo "rode com sudo" >&2; exit 1; }
for v in HUGGSOS_ACCESS_EQUIPE HUGGSOS_ACCESS_AUD; do
  grep -Eq "^$v=.+" "$PAINEL_ENV" 2>/dev/null || { echo "falta $v em $PAINEL_ENV; o painel não é instalado sem o Access" >&2; exit 1; }
done
como() { sudo -u "$DONO" env HOME="$RUNTIME" npm_config_cache="$RUNTIME/.npm" "$@"; }

echo "== 1. código: $RAMO"
como git -C "$APP" fetch --quiet origin "+refs/heads/$RAMO:refs/remotes/origin/$RAMO"  # o clone da VPS é de uma branch só
como git -C "$APP" checkout --quiet -B "$RAMO" "origin/$RAMO"
como git -C "$APP" log --oneline -1

install -d -o "$DONO" -g "$DONO" -m 700 "$RUNTIME/backups"
if [ -f "$BANCO" ]; then
  # a migração do núcleo (Fase 4) troca tabelas; a cópia consistente sai antes de qualquer serviço reiniciar
  copia="$RUNTIME/backups/demands-$(date -u +%Y%m%dT%H%M%SZ).db"
  como "$VENV/bin/python" -c "import sqlite3,sys; a=sqlite3.connect(sys.argv[1]); b=sqlite3.connect(sys.argv[2]); a.backup(b); b.close()" "$BANCO" "$copia"
  echo "backup do banco: $copia"
fi
if [ -d "$ARTEFATOS" ]; then
  arq="$RUNTIME/backups/artefatos-$(date -u +%Y%m%dT%H%M%SZ).tar.gz"
  tar -czf "$arq" -C "$RUNTIME" artefatos
  chown "$DONO:$DONO" "$arq"; chmod 600 "$arq"
  echo "backup dos artefatos: $arq"
fi

echo "== 2. dependências e front"
como "$VENV/bin/pip" install --quiet -r "$APP/requirements.txt"
if [ -z "$DIST" ]; then
  arvore=$(como git -C "$APP" rev-parse HEAD:painel)
  repo=$(como git -C "$APP" remote get-url origin | sed -E 's#\.git$##; s#^git@github.com:#https://github.com/#')
  baixa=$(mktemp -d)
  trap 'rm -rf "$baixa"' EXIT
  for f in painel-dist.tgz painel-dist.tgz.sha256; do
    curl -fsSL --proto '=https' -o "$baixa/$f" "$repo/releases/download/painel-$arvore/$f"       || { echo "o CI ainda não publicou o front de painel-$arvore; espere o job terminar" >&2; exit 1; }
  done
  (cd "$baixa" && sha256sum -c --quiet painel-dist.tgz.sha256) || { echo "sha256 do front não confere" >&2; exit 1; }
  DIST="$baixa/painel-dist.tgz"
  echo "front do CI: painel-$arvore"
fi
if [ -n "$DIST" ]; then
  como rm -rf "$APP/painel/dist.novo"
  como mkdir -p "$APP/painel/dist.novo"
  tar -xzf "$DIST" -C "$APP/painel/dist.novo" --no-same-owner
  chown -R "$DONO:$DONO" "$APP/painel/dist.novo"
  como rm -rf "$APP/painel/dist"
  como mv "$APP/painel/dist.novo" "$APP/painel/dist"
  [ -f "$APP/painel/dist/index.html" ] || { echo "o --dist não tem index.html na raiz" >&2; exit 1; }
fi

echo "== 3. fichas e banco fora do repositório (ADR-009)"
install -d -o "$DONO" -g "$DONO" -m 750 "$FICHAS" "$RUNTIME" "$ARTEFATOS"
# o banco de orçamento fica em $APP/.runtime e o cerebro precisa poder criá-lo
install -d -o "$DONO" -g "$DONO" -m 750 "$APP/.runtime"
# mapa e-mail -> papel: nasce vazio (ninguém entra) e nunca é sobrescrito
[ -e "$PAPEIS" ] || install -m 640 -o "$DONO" -g "$DONO" /dev/null "$PAPEIS"
# -n: nunca sobrescreve o que já está na VPS; só traz arquivos novos (uma auditoria nova, por exemplo)
cp -rn "$APP/fichas/_modelos" "$APP/fichas/assistente-pessoal" "$FICHAS/"
chown -R "$DONO:$DONO" "$FICHAS"
chmod -R u+rwX,g+rX,g-w,o-rwx "$FICHAS"

echo "== 4. serviços"
# a unidade do cérebro vai inteira daqui (antes o arquivo base só existia na VPS, com um drop-in por cima)
cat > /etc/systemd/system/cerebro-mcp.service <<EOF
[Unit]
Description=HuggsOS - servidor MCP do cérebro (loopback)
After=network.target

[Service]
User=$DONO
Group=$DONO
WorkingDirectory=$APP
Environment=BRAIN_VAULT_DIR=$BASE/vault
Environment=BRAIN_PROFILES_DIR=$BASE/perfis
Environment=BRAIN_PROFILE=pessoal
Environment=BRAIN_INDEX_PATH=$RUNTIME/indice-busca.db
Environment=BRAIN_FICHAS_DIR=$FICHAS
Environment=BRAIN_DEMANDS_DB=$BANCO
Environment=CEREBRO_HTTP=127.0.0.1:8765
ExecStart=$VENV/bin/python $APP/mcp_servers/cerebro_mcp.py
Restart=on-failure
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true
ReadWritePaths=$BASE

[Install]
WantedBy=multi-user.target
EOF
rm -f /etc/systemd/system/cerebro-mcp.service.d/fichas-e-demandas.conf  # já está na unidade acima
cat > /etc/systemd/system/huggsos-painel.service <<EOF
[Unit]
Description=HuggsOS - painel (socket Unix, sem porta)
After=network.target

[Service]
User=$DONO
Group=$DONO
WorkingDirectory=$APP
Environment=BRAIN_VAULT_DIR=$BASE/vault
Environment=BRAIN_PROFILES_DIR=$BASE/perfis
Environment=BRAIN_PROFILE=pessoal
Environment=BRAIN_INDEX_PATH=$RUNTIME/indice-busca.db
Environment=BRAIN_FICHAS_DIR=$FICHAS
Environment=BRAIN_DEMANDS_DB=$BANCO
Environment=PAINEL_UDS=$SOQUETE
Environment=BRAIN_ARTEFATOS_DIR=$ARTEFATOS
Environment=HUGGSOS_PAPEIS=$PAPEIS
EnvironmentFile=$PAINEL_ENV
RuntimeDirectory=huggsos
RuntimeDirectoryMode=0750
UMask=0007
ExecStart=$VENV/bin/python $APP/backend/painel_api.py
Restart=on-failure
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true
ReadWritePaths=$BASE

[Install]
WantedBy=multi-user.target
EOF
# despachante (ADR-007 da ficha): só com o arquivo de variáveis que o mantenedor cria na VPS
# (HUGGSOS_LINK_BASE, HUGGSOS_TELEGRAM_CHAT, TELEGRAM_TOKEN_ARQUIVO)
# O token do bot vai num arquivo do cerebro, ex.: $RUNTIME/telegram-token (cerebro:cerebro, 0600),
# porque o serviço roda com ProtectHome e o token não pode ficar em variável visível no systemctl show.
DESPACHANTE_ENV=$RUNTIME/despachante.env
if [ -f "$DESPACHANTE_ENV" ]; then
  cat > /etc/systemd/system/huggsos-despachante.service <<EOF
[Unit]
Description=HuggsOS - despachante (pede confirmações pelo Telegram)
After=network.target huggsos-painel.service

[Service]
User=$DONO
Group=$DONO
WorkingDirectory=$APP
Environment=BRAIN_PROFILES_DIR=$BASE/perfis
Environment=BRAIN_PROFILE=pessoal
Environment=BRAIN_FICHAS_DIR=$FICHAS
Environment=BRAIN_DEMANDS_DB=$BANCO
EnvironmentFile=$DESPACHANTE_ENV
Environment=PYTHONUNBUFFERED=1
UMask=0007
ExecStart=$VENV/bin/python $APP/cli.py despachante
Restart=on-failure
RestartSec=10
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true
ReadWritePaths=$BASE

[Install]
WantedBy=multi-user.target
EOF
fi
# A ponte (abaixo) é o único leitor do Telegram quando existe o usuário openbot: só um consumidor de getUpdates por bot.
PONTE=0
if [ -f "$DESPACHANTE_ENV" ] && id openbot >/dev/null 2>&1; then PONTE=1; fi
COLETOR="coletor rodar"
if [ "$PONTE" = 1 ]; then COLETOR="coletor rodar --sem-telegram"; fi
# Coletor de hora em hora (Fase 7): lê as mensagens do mantenedor ao bot e os commits do app, e propõe assuntos.
# Briefing às 7h30 e relatório no domingo às 20h (Fase 6): só enfileiram; o despachante entrega. A chave por dia
# e por semana na outbox impede mensagem repetida, então Persistent pode recuperar um disparo perdido.
# Vigia a cada 5 min: avisa direto pelo Telegram o serviço que parou de bater o pulso.
# Descoberta de hora em hora, aos 20 min para não coincidir com o coletor: abre demandas em intake, sem triagem.
# Orquestrador a cada 10 min: política e envio da fase ao dono pelo relay. O socket do relay é do grupo $DONO, que já é o
# grupo destas unidades (como na ponte). Os donos ligados vêm de HUGGSOS_DONOS no $DESPACHANTE_ENV (vazio: não envia).
# Digest às 8h: só enfileira, com chave por dia; o despachante entrega.
# Sinais a cada 2 min: linha nova na planilha pessoal vira um aviso direto (core/sinais.py). Sem
# HUGGSOS_SINAIS_PLANILHA no $DESPACHANTE_ENV não lê nada; a chave da conta de serviço fica em $RUNTIME/google-sinais.json.
if [ -f "$DESPACHANTE_ENV" ]; then
  for nome in briefing:"briefing enviar":"*-*-* 07:30:00 America/Sao_Paulo" \
              relatorio:"briefing semanal":"Sun *-*-* 20:00:00 America/Sao_Paulo" \
              "coletor:$COLETOR:*-*-* *:15:00" \
              vigia:"vigia":"*-*-* *:0/5:00" \
              sinais:"sinais":"*-*-* *:0/2:00" \
              descoberta:"descoberta rodar":"*-*-* *:20:00"               orquestrador:"orquestrador volta":"*-*-* *:0/10:00"               digest:"digest enviar":"*-*-* 08:00:00 America/Sao_Paulo"; do
    unidade=${nome%%:*}; resto=${nome#*:}; comando=${resto%%:*}; quando=${resto#*:}
    cat > /etc/systemd/system/huggsos-$unidade.service <<EOF
[Unit]
Description=HuggsOS - $comando

[Service]
Type=oneshot
User=$DONO
Group=$DONO
WorkingDirectory=$APP
Environment=BRAIN_PROFILES_DIR=$BASE/perfis
Environment=BRAIN_PROFILE=pessoal
Environment=BRAIN_FICHAS_DIR=$FICHAS
Environment=BRAIN_DEMANDS_DB=$BANCO
Environment=BRAIN_VAULT_DIR=$BASE/vault
Environment=HUGGSOS_REPOS=$APP
EnvironmentFile=$DESPACHANTE_ENV
UMask=0007
ExecStart=$VENV/bin/python $APP/cli.py $comando
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true
ReadWritePaths=$BASE
EOF
    cat > /etc/systemd/system/huggsos-$unidade.timer <<EOF
[Unit]
Description=HuggsOS - $comando no horário

[Timer]
OnCalendar=$quando
Persistent=true

[Install]
WantedBy=timers.target
EOF
  done
fi
# Ponte Telegram -> OpenBot. O relay roda como `openbot` (lê o token da automação do OpenBot, que nunca sai dele) e só
# atende um socket Unix do grupo do cerebro; a ponte roda como cerebro e lê o Telegram por long polling.
# O agente do OpenBot vem de $RUNTIME/openbot-agente (nome ou id), ou é o único com Local scripts ligado.
if [ "$PONTE" = 1 ]; then
  install -D -m 755 -o root -g root "$APP/scripts/openbot_relay.py" /usr/local/lib/huggsos/openbot_relay.py
  AGENTE_OPENBOT=""
  if [ -f "$RUNTIME/openbot-agente" ]; then
    AGENTE_OPENBOT=$(head -c 80 "$RUNTIME/openbot-agente" | tr -cd 'A-Za-z0-9 _.-')
  fi
  cat > /etc/systemd/system/huggsos-openbot.socket <<EOF
[Unit]
Description=HuggsOS - relay da ponte para o OpenBot (socket)

[Socket]
ListenStream=/run/huggsos-openbot/relay.sock
Accept=yes
MaxConnections=2
# o socket é do root: o openbot recebe só a conexão aceita, não pode abrir o socket a outros usuários
SocketUser=root
SocketGroup=$DONO
SocketMode=0660

[Install]
WantedBy=sockets.target
EOF
  cat > /etc/systemd/system/huggsos-openbot@.service <<EOF
[Unit]
Description=HuggsOS - relay da ponte para o OpenBot

[Service]
User=openbot
Group=openbot
StandardInput=socket
StandardOutput=socket
StandardError=journal
Environment="HUGGSOS_OPENBOT_AGENTE=$AGENTE_OPENBOT"
ExecStart=/usr/bin/python3 -I /usr/local/lib/huggsos/openbot_relay.py
RuntimeMaxSec=90
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true
IPAddressDeny=any
IPAddressAllow=localhost
EOF
  cat > /etc/systemd/system/huggsos-ponte.service <<EOF
[Unit]
Description=HuggsOS - ponte Telegram para o OpenBot (responde sem pedir ok)
After=network.target huggsos-despachante.service huggsos-openbot.socket

[Service]
User=$DONO
Group=$DONO
WorkingDirectory=$APP
Environment=BRAIN_PROFILES_DIR=$BASE/perfis
Environment=BRAIN_PROFILE=pessoal
Environment=BRAIN_FICHAS_DIR=$FICHAS
Environment=BRAIN_DEMANDS_DB=$BANCO
EnvironmentFile=$DESPACHANTE_ENV
Environment=PYTHONUNBUFFERED=1
UMask=0007
ExecStart=$VENV/bin/python $APP/cli.py ponte
Restart=always
RestartSec=10
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true
ReadWritePaths=$RUNTIME

[Install]
WantedBy=multi-user.target
EOF
fi
# Agente ReAct (Fase 5) com o modelo local do Ollama, que roda só em 127.0.0.1:11434 (contêiner `ollama`).
# Sem o contêiner não há modelo, então a unit só é instalada quando ele existe.
AGENTE=0
if [ -f "$DESPACHANTE_ENV" ] && docker inspect ollama >/dev/null 2>&1; then
  AGENTE=1
  cat > /etc/systemd/system/huggsos-agente.service <<EOF
[Unit]
Description=HuggsOS - agente ReAct (modelo local)
After=network.target docker.service huggsos-despachante.service

[Service]
User=$DONO
Group=$DONO
WorkingDirectory=$APP
Environment=BRAIN_VAULT_DIR=$BASE/vault
Environment=BRAIN_PROFILES_DIR=$BASE/perfis
Environment=BRAIN_PROFILE=pessoal
Environment=BRAIN_INDEX_PATH=$RUNTIME/indice-busca.db
Environment=BRAIN_FICHAS_DIR=$FICHAS
Environment=BRAIN_DEMANDS_DB=$BANCO
Environment=OLLAMA_URL=http://127.0.0.1:11434
Environment=PYTHONUNBUFFERED=1
UMask=0007
# espera o Ollama responder (o contêiner sobe depois do docker.service); sem ele, a unit não sobe
ExecStartPre=/bin/sh -c 'for i in \$\$(seq 1 60); do curl -sf -o /dev/null http://127.0.0.1:11434/api/tags && exit 0; sleep 2; done; exit 1'
ExecStart=$VENV/bin/python $APP/cli.py agente rodar
Restart=on-failure
RestartSec=30
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true
# o processo lê o que o modelo escreve: escreve só no runtime e fala só com a própria máquina
ReadWritePaths=$RUNTIME
IPAddressDeny=any
IPAddressAllow=localhost

[Install]
WantedBy=multi-user.target
EOF
fi
systemctl daemon-reload
if [ "$AGENTE" = 1 ]; then
  systemctl enable --quiet huggsos-agente
  systemctl restart huggsos-agente
fi
if [ "$PONTE" = 1 ]; then
  systemctl enable --quiet huggsos-openbot.socket
  systemctl restart huggsos-openbot.socket  # aplica mudança de dono ou modo do socket
  systemctl enable --quiet huggsos-ponte
  systemctl restart huggsos-ponte
fi
if [ -f "$DESPACHANTE_ENV" ]; then
  systemctl enable --quiet --now huggsos-briefing.timer huggsos-relatorio.timer huggsos-coletor.timer huggsos-vigia.timer huggsos-sinais.timer huggsos-descoberta.timer     huggsos-orquestrador.timer huggsos-digest.timer
fi
systemctl enable --quiet huggsos-painel
systemctl restart cerebro-mcp huggsos-painel
if [ -f "$DESPACHANTE_ENV" ]; then
  systemctl enable --quiet huggsos-despachante
  systemctl restart huggsos-despachante
else
  echo "despachante não instalado: falta $DESPACHANTE_ENV"
fi
for _ in $(seq 1 30); do [ -S "$SOQUETE" ] && break; sleep 0.5; done

echo "== 5. verificações"
falhou=0
systemctl list-timers --no-pager 'huggsos-*' | sed -n '1,5p'
for s in huggsos-painel cerebro-mcp; do
  printf '%-16s %s\n' "$s" "$(systemctl is-active "$s" || true)"
  [ "$(systemctl is-active "$s" || true)" = active ] || falhou=1
done
# Sem o JWT do Access o socket não mostra dados: confere que o front sai e que a API recusa quem não se identifica.
for par in "/ 200" "/api/eu 401" "/api/demandas 401"; do
  set -- $par
  codigo=$(sudo -u "$DONO" curl -s -o /dev/null -w '%{http_code}' --unix-socket "$SOQUETE" "http://x$1" || true)
  echo "$1 -> $codigo (esperado $2)"
  [ "$codigo" = "$2" ] || falhou=1
done
if sudo -u openbot curl -s -o /dev/null --unix-socket "$SOQUETE" http://x/api/projetos 2>/dev/null; then
  echo "openbot ALCANÇOU o painel: isso não pode acontecer"; falhou=1
else
  echo "openbot não alcança o painel (permissão negada no socket): ok"
fi
if [ -f "$DESPACHANTE_ENV" ]; then
  printf '%-16s %s\n' huggsos-despachante "$(systemctl is-active huggsos-despachante || true)"
  [ "$(systemctl is-active huggsos-despachante || true)" = active ] || falhou=1
fi
if [ "$PONTE" = 1 ]; then
  for s in huggsos-openbot.socket huggsos-ponte; do
    printf '%-22s %s\n' "$s" "$(systemctl is-active "$s" || true)"
    [ "$(systemctl is-active "$s" || true)" = active ] || falhou=1
  done
fi
if [ "$AGENTE" = 1 ]; then
  printf '%-16s %s\n' huggsos-agente "$(systemctl is-active huggsos-agente || true)"
  [ "$(systemctl is-active huggsos-agente || true)" = active ] || falhou=1
fi
ls -ld /run/huggsos "$SOQUETE"
exit $falhou
