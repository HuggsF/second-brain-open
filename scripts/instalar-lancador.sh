#!/usr/bin/env bash
# Instala o lançador das sessões do Claude Code na VPS (idempotente).
#
#   sudo bash instalar-lancador.sh
#
# Roda como root. O lançador roda como o usuário de sistema `huggsos-lancador` (sem login), com Podman rootless:
# ninguém entra no grupo do motor de contêineres e nada escuta em rede. Atende o socket Unix
# /run/huggsos-lancador/lancador.sock (0660, grupo huggsos-sessoes: o cerebro e quem rodou o sudo).
# O token vem do mantenedor em /srv/huggsos/runtime/claude-token (root, 0600) e chega ao serviço só pelo
# LoadCredential do systemd; o serviço não enxerga /srv/huggsos/runtime. Sem o token, instala e não liga a unidade.
set -euo pipefail

BASE=/srv/huggsos
APP=$BASE/app
VENV=$APP/.venv
TOKEN=$BASE/runtime/claude-token
DONO=huggsos-lancador
GRUPO=huggsos-sessoes
CASA=/var/lib/huggsos-lancador        # StateDirectory da unidade: banco, clone e sessões ficam aqui
CLONE=$CASA/repo.git
SESSOES=$CASA/sessoes
UNIDADE=/etc/systemd/system/huggsos-lancador.service

[ "$(id -u)" -eq 0 ] || { echo "rode com sudo" >&2; exit 1; }

echo "== 1. pacotes"
precisa=""
command -v podman >/dev/null 2>&1 || precisa="$precisa podman"
command -v newuidmap >/dev/null 2>&1 || precisa="$precisa uidmap"
dpkg -s dbus-user-session >/dev/null 2>&1 || precisa="$precisa dbus-user-session"  # o bus do usuário que o podman usa
if [ -n "$precisa" ]; then
  apt-get update -qq
  DEBIAN_FRONTEND=noninteractive apt-get install -y -qq $precisa
fi
# keep-id:uid=1000,gid=1000 (o usuário trabalho da imagem) exige Podman 4.3 ou mais novo
VERSAO_PODMAN=$(podman version --format '{{.Client.Version}}')
if [ "$(printf '4.3
%s
' "$VERSAO_PODMAN" | sort -V | head -n1)" != 4.3 ]; then
  echo "Podman $VERSAO_PODMAN é antigo: as sessões precisam do 4.3 ou mais novo (keep-id com uid)" >&2; exit 1
fi

echo "== 2. usuário e grupo"
getent group "$GRUPO" >/dev/null || groupadd --system "$GRUPO"
if ! id "$DONO" >/dev/null 2>&1; then
  useradd --system --gid "$GRUPO" --home-dir "$CASA" --create-home --shell /usr/sbin/nologin "$DONO"
fi
# faixas de subuid/subgid para o rootless (useradd --system não cria): a que já existe fica; senão, a próxima
# faixa livre depois de todas as dos outros usuários (cerebro, openbot, mantenedor), a mesma nos dois arquivos
touch /etc/subuid /etc/subgid
if ! grep -q "^$DONO:" /etc/subuid || ! grep -q "^$DONO:" /etc/subgid; then
  INICIO=$(awk -F: 'BEGIN { m = 100000 } NF == 3 && $2 + $3 > m { m = $2 + $3 } END { print m }' /etc/subuid /etc/subgid)
  FIM=$((INICIO + 65536 - 1))
  grep -q "^$DONO:" /etc/subuid || usermod --add-subuids "$INICIO-$FIM" "$DONO"
  grep -q "^$DONO:" /etc/subgid || usermod --add-subgids "$INICIO-$FIM" "$DONO"
fi
# quem fala com o lançador: o painel (cerebro) e quem rodou o sudo
id cerebro >/dev/null 2>&1 && usermod -aG "$GRUPO" cerebro
if [ -n "${SUDO_USER:-}" ] && [ "$SUDO_USER" != root ]; then usermod -aG "$GRUPO" "$SUDO_USER"; fi
loginctl enable-linger "$DONO"  # o systemd do usuário (e /run/user/<uid>) existe sem login
UIDL=$(id -u "$DONO")
for _ in $(seq 1 20); do [ -d "/run/user/$UIDL" ] && break; sleep 0.5; done
como() { sudo -u "$DONO" env HOME="$CASA" XDG_RUNTIME_DIR="/run/user/$UIDL" "$@"; }

echo "== 3. pastas, clone e configuração dos MCPs"
install -d -o "$DONO" -g "$GRUPO" -m 750 "$CASA" "$SESSOES"
install -d -o "$DONO" -g "$GRUPO" -m 700 "$SESSOES/worktrees" "$SESSOES/estado"
install -d -o "$DONO" -g "$GRUPO" -m 755 "$SESSOES/sockets"
install -m 644 -o "$DONO" -g "$GRUPO" "$APP/deploy/claude/mcp.json" "$SESSOES/sockets/mcp.json"
# clone próprio (bare) do HuggsOS: as worktrees das sessões nunca escrevem no app do cerebro
ORIGEM=$(sudo -u cerebro git -C "$APP" remote get-url origin)
[ -d "$CLONE" ] || como git clone --quiet --bare "$ORIGEM" "$CLONE"
como git -C "$CLONE" fetch --quiet origin '+refs/heads/*:refs/heads/*'

echo "== 4. imagem"
VERSAO=$(sed -nE 's#.*claude\.ai/install\.sh \| bash -s ([0-9]+\.[0-9]+\.[0-9]+).*#\1#p' "$APP/deploy/claude/Containerfile")
[ -n "$VERSAO" ] || { echo "versão do Claude Code não encontrada no Containerfile" >&2; exit 1; }
CONTEXTO=$(mktemp -d)
trap 'rm -rf "$CONTEXTO"' EXIT
cp "$APP/deploy/claude/Containerfile" "$APP/requirements.txt" "$CONTEXTO/"
chown -R "$DONO:$GRUPO" "$CONTEXTO"
(cd "$CONTEXTO" && como podman build --quiet -t "localhost/huggsos-claude:$VERSAO" -f Containerfile .)
como podman tag "localhost/huggsos-claude:$VERSAO" localhost/huggsos-claude:latest  # a que o serviço usa
echo "imagem: localhost/huggsos-claude:$VERSAO"

echo "== 5. unidade"
cat > "$UNIDADE" <<UNIT
[Unit]
Description=HuggsOS - lançador das sessões do Claude Code (socket Unix, Podman rootless)
After=network-online.target user@$UIDL.service
Wants=network-online.target

[Service]
User=$DONO
Group=$GRUPO
WorkingDirectory=$CASA
Environment=HOME=$CASA
Environment=XDG_RUNTIME_DIR=/run/user/$UIDL
Environment=DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$UIDL/bus
Environment=HUGGSOS_REPO=$CLONE
Environment=HUGGSOS_LANCADOR_SOCK=/run/huggsos-lancador/lancador.sock
Environment=PYTHONUNBUFFERED=1
# o token: o systemd lê o arquivo como root e entrega só ele em \$CREDENTIALS_DIRECTORY/claude-token
LoadCredential=claude-token:/srv/huggsos/runtime/claude-token
StateDirectory=huggsos-lancador
StateDirectoryMode=0750
RuntimeDirectory=huggsos-lancador
RuntimeDirectoryMode=0750
UMask=0077
# atualiza o clone antes de abrir worktrees; sem rede, segue com o que tem
# NoNewPrivileges desliga o setuid do newuidmap: o "+" recria o namespace do usuário fora dele (vale após reboot)
ExecStartPre=+/usr/sbin/runuser -u huggsos-lancador -- env HOME=$CASA XDG_RUNTIME_DIR=/run/user/$UIDL podman system migrate
ExecStartPre=-/usr/bin/git -C $CLONE fetch --quiet origin +refs/heads/*:refs/heads/*
ExecStart=$VENV/bin/python $APP/cli.py sessao lancador --banco $CASA/sessoes.db --raiz $SESSOES
Restart=on-failure
RestartSec=10
NoNewPrivileges=yes
ProtectSystem=strict
PrivateTmp=true
ReadWritePaths=$CASA -/run/user/$UIDL
InaccessiblePaths=/srv/huggsos/runtime

[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload

if [ ! -s "$TOKEN" ]; then
  cat <<MSG
Unidade instalada e NÃO ligada: falta o token.
  1. Na sua máquina: claude setup-token
  2. Na VPS:  sudo install -m 600 -o root -g root /dev/null $TOKEN
              sudo nano $TOKEN    # cole o valor; nunca em linha de comando nem no histórico
  3. Rode este script de novo.
MSG
  exit 0
fi
chown root:root "$TOKEN"; chmod 600 "$TOKEN"
systemctl enable --quiet huggsos-lancador
systemctl restart huggsos-lancador
for _ in $(seq 1 30); do [ -S /run/huggsos-lancador/lancador.sock ] && break; sleep 0.5; done

echo "== 6. verificações"
falhou=0
# namespace do usuário quebrado (subuid, newuidmap) falha aqui, não na primeira sessão
como podman run --rm localhost/huggsos-claude:latest true || { echo "podman rootless não roda a imagem"; falhou=1; }
printf '%-18s %s\n' huggsos-lancador "$(systemctl is-active huggsos-lancador || true)"
[ "$(systemctl is-active huggsos-lancador || true)" = active ] || falhou=1
ls -l /run/huggsos-lancador/lancador.sock || falhou=1
if como test -r "$TOKEN"; then echo "o $DONO LÊ o token direto: isso não pode acontecer"; falhou=1; fi
if id openbot >/dev/null 2>&1 && sudo -u openbot test -w /run/huggsos-lancador/lancador.sock 2>/dev/null; then
  echo "openbot alcança o lançador: isso não pode acontecer"; falhou=1
fi
exit $falhou
