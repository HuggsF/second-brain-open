#!/usr/bin/env python3
"""Relay da ponte: roda como o usuário `openbot`, uma conexão por vez (socket do systemd com Accept=yes).

Lê uma linha JSON {"texto", "id"} da entrada, manda ao agente do OpenBot pela API de automação local (a mesma do
`openbot-cli run --wait`) e escreve uma linha JSON {"ok": true, "resposta"} ou {"ok": false, "erro"}. O token do
OpenBot fica com o `openbot`: nunca sai daqui, nem em mensagem de erro. Só biblioteca padrão: o `openbot` não lê o
venv do app.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

AUTOMACAO = Path(os.environ.get("OPENBOT_AUTOMATION_DIR", "/var/lib/openbot/.config/OpenBot/automation"))
AGENTE = os.environ.get("HUGGSOS_OPENBOT_AGENTE", "").strip()
ESPERA_S = int(os.environ.get("HUGGSOS_OPENBOT_ESPERA_S", "300"))
MAX_TEXTO = 8000
_ID = re.compile(r"^tg-[0-9-]{1,40}$")
_FIM = {"completed", "failed", "interrupted", "cancelled"}


class Recusa(Exception):
    """Motivo seguro de mostrar: sem URL, token nem corpo de resposta."""


def _conexao() -> tuple[str, str]:
    try:
        url = (AUTOMACAO / "url").read_text(encoding="utf-8").strip()
        token = (AUTOMACAO / "token").read_text(encoding="utf-8").strip()
    except OSError:
        raise Recusa("OpenBot sem automação: ligue Local scripts no agente") from None
    if not url.startswith("http://127.0.0.1:") and not url.startswith("http://localhost:"):
        raise Recusa("a API de automação do OpenBot não está em loopback")
    return url, token


def _chamar(url: str, token: str, metodo: str, caminho: str, corpo: dict | None = None):
    dados = None if corpo is None else json.dumps(corpo).encode("utf-8")
    pedido = urllib.request.Request(url + caminho, data=dados, method=metodo,
                                    headers={"authorization": f"Bearer {token}",
                                             **({"content-type": "application/json"} if dados else {})})
    try:
        with urllib.request.urlopen(pedido, timeout=30) as r:
            texto = r.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        raise Recusa(f"OpenBot respondeu HTTP {exc.code}") from None
    except (urllib.error.URLError, OSError) as exc:
        raise Recusa(f"OpenBot fora de alcance ({type(exc).__name__})") from None
    try:
        return json.loads(texto) if texto else None
    except ValueError:
        raise Recusa("OpenBot respondeu algo que não é JSON") from None


def _agente(url: str, token: str) -> str:
    agentes = _chamar(url, token, "GET", "/v1/agents")
    if not isinstance(agentes, list):
        raise Recusa("lista de agentes inválida")
    if AGENTE:
        achados = [a for a in agentes if isinstance(a, dict) and (a.get("id") == AGENTE
                   or str(a.get("name", "")).strip().lower() == AGENTE.lower())]
    else:
        achados = [a for a in agentes if isinstance(a, dict)]
    if len(achados) != 1:
        raise Recusa(f"{len(achados)} agentes com Local scripts batem; diga qual em HUGGSOS_OPENBOT_AGENTE")
    return str(achados[0]["id"])


def responder(pedido: object, dormir=time.sleep, relogio=time.monotonic) -> str:
    if not isinstance(pedido, dict) or not isinstance(pedido.get("texto"), str) or not isinstance(pedido.get("id"), str):
        raise Recusa("pedido inválido")
    texto, id = pedido["texto"].strip(), pedido["id"]
    if not texto or len(texto) > MAX_TEXTO or not _ID.match(id):
        raise Recusa("pedido inválido")
    url, token = _conexao()
    agente = _agente(url, token)
    base = f"/v1/agents/{agente}"
    recibo = _chamar(url, token, "POST", f"{base}/messages", {"text": texto, "clientMessageId": id})
    entregas = [d for d in (recibo or {}).get("deliveries", []) if isinstance(d, dict)
                and d.get("recipientAgentId") == agente]
    if not entregas:
        raise Recusa("OpenBot não pôs a mensagem na fila")
    entrega = str(entregas[0]["id"])
    fim = relogio() + ESPERA_S
    while True:
        estado = _chamar(url, token, "GET", f"{base}/deliveries/{entrega}") or {}
        status = estado.get("status")
        if status == "completed":
            resposta = estado.get("answer")
            if not isinstance(resposta, str):
                raise Recusa("o agente terminou sem resposta")
            return resposta
        if status in _FIM:
            raise Recusa(f"a vez do agente terminou como {status}")
        pendente = _chamar(url, token, "GET", f"{base}/pending") or {}
        if any(pendente.get(k) for k in ("prompts", "approvals", "browserTakeovers")):
            raise Recusa("o agente espera uma pessoa no OpenBot")
        if relogio() >= fim:
            raise Recusa("o agente passou do tempo")
        dormir(2)


def main() -> int:
    linha = sys.stdin.buffer.readline(64_000)
    try:
        resposta = {"ok": True, "resposta": responder(json.loads(linha))}
    except ValueError:
        resposta = {"ok": False, "erro": "pedido não é JSON"}
    except Recusa as exc:
        resposta = {"ok": False, "erro": str(exc)}
    except Exception as exc:  # nada de traceback para o outro lado do socket
        resposta = {"ok": False, "erro": f"falha no relay ({type(exc).__name__})"}
    sys.stdout.write(json.dumps(resposta, ensure_ascii=False) + "\n")
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
