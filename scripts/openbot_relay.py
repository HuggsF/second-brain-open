#!/usr/bin/env python3
"""Relay da ponte: roda como o usuário `openbot`, uma conexão por vez (socket do systemd com Accept=yes).

Lê uma linha JSON e escreve uma linha JSON. Duas operações rápidas, sem esperar o agente terminar:
- {"op": "enviar", "texto", "id"} põe a mensagem na fila do agente (API de automação local do OpenBot, a mesma do
  `openbot-cli run`) e devolve {"ok": true, "entrega"};
- {"op": "consultar", "entrega"} devolve {"ok": true, "status", "resposta", "espera_pessoa"}.
Com o campo opcional "agente" (nome, sem diferença de maiúsculas), as duas falam com esse agente da lista do OpenBot;
zero ou mais de um com o nome é recusa. Sem ele, vale HUGGSOS_OPENBOT_AGENTE ou o único agente com Local scripts.
Erro: {"ok": false, "erro"}. O token do OpenBot fica com o `openbot`: nunca sai daqui, nem em erro nem dentro de
uma resposta do agente. Só biblioteca padrão: o `openbot` não lê o venv do app.
"""
from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

AUTOMACAO = Path(os.environ.get("OPENBOT_AUTOMATION_DIR", "/var/lib/openbot/.config/OpenBot/automation"))
AGENTE = os.environ.get("HUGGSOS_OPENBOT_AGENTE", "").strip()
MAX_TEXTO = 8000
_ID = re.compile(r"^(tg-[0-9-]{1,40}|fase-[A-Za-z0-9-]{1,60})$")
_ENTREGA = re.compile(r"^[A-Za-z0-9_-]{1,100}$")


class Recusa(Exception):
    """Motivo seguro de mostrar: sem URL, token nem corpo de resposta."""


def _conexao() -> tuple[str, str]:
    try:
        url = (AUTOMACAO / "url").read_text(encoding="utf-8").strip()
        token = (AUTOMACAO / "token").read_text(encoding="utf-8").strip()
    except OSError:
        raise Recusa("OpenBot sem automação: ligue Local scripts no agente") from None
    partes = urllib.parse.urlsplit(url)
    if partes.scheme != "http" or partes.hostname not in ("127.0.0.1", "localhost") or partes.username:
        raise Recusa("a API de automação do OpenBot não está em loopback")
    return url.rstrip("/"), token


def _chamar(url: str, token: str, metodo: str, caminho: str, corpo: dict | None = None):
    dados = None if corpo is None else json.dumps(corpo).encode("utf-8")
    pedido = urllib.request.Request(url + caminho, data=dados, method=metodo,
                                    headers={"authorization": f"Bearer {token}",
                                             **({"content-type": "application/json"} if dados else {})})
    try:
        with urllib.request.urlopen(pedido, timeout=20) as r:
            texto = r.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        raise Recusa(f"OpenBot respondeu HTTP {exc.code}") from None
    except (urllib.error.URLError, OSError) as exc:
        raise Recusa(f"OpenBot fora de alcance ({type(exc).__name__})") from None
    try:
        return json.loads(texto) if texto else None
    except ValueError:
        raise Recusa("OpenBot respondeu algo que não é JSON") from None


def _agente(url: str, token: str, nome: str | None = None) -> str:
    agentes = [a for a in (_chamar(url, token, "GET", "/v1/agents") or []) if isinstance(a, dict)]
    if nome is not None:
        agentes = [a for a in agentes if str(a.get("name", "")).strip().lower() == nome.lower()]
    elif AGENTE:
        agentes = [a for a in agentes if a.get("id") == AGENTE or str(a.get("name", "")).strip().lower() == AGENTE.lower()]
    if len(agentes) != 1:
        raise Recusa(f"{len(agentes)} agentes com Local scripts batem; diga qual em HUGGSOS_OPENBOT_AGENTE"
                     if nome is None else f"{len(agentes)} agentes com o nome pedido")
    return urllib.parse.quote(str(agentes[0]["id"]), safe="")


def _nome(pedido: dict) -> str | None:
    """O campo `agente`, se veio: texto curto e não vazio."""
    if "agente" not in pedido:
        return None
    nome = pedido["agente"]
    if not isinstance(nome, str) or not nome.strip() or len(nome) > 80:
        raise Recusa("pedido inválido")
    return nome.strip()


def enviar(pedido: dict) -> dict:
    texto, id = pedido.get("texto"), pedido.get("id")
    if not isinstance(texto, str) or not texto.strip() or len(texto) > MAX_TEXTO or not isinstance(id, str) \
            or not _ID.match(id):
        raise Recusa("pedido inválido")
    nome = _nome(pedido)
    url, token = _conexao()
    agente = _agente(url, token, nome)
    recibo = _chamar(url, token, "POST", f"/v1/agents/{agente}/messages", {"text": texto.strip(), "clientMessageId": id})
    entregas = [d for d in (recibo or {}).get("deliveries", []) if isinstance(d, dict)
                and urllib.parse.quote(str(d.get("recipientAgentId")), safe="") == agente]
    if not entregas or not _ENTREGA.match(str(entregas[0].get("id", ""))):
        raise Recusa("OpenBot não pôs a mensagem na fila")
    return {"ok": True, "entrega": str(entregas[0]["id"])}


def consultar(pedido: dict) -> dict:
    entrega = pedido.get("entrega")
    if not isinstance(entrega, str) or not _ENTREGA.match(entrega):
        raise Recusa("pedido inválido")
    nome = _nome(pedido)
    url, token = _conexao()
    agente = _agente(url, token, nome)
    estado = _chamar(url, token, "GET", f"/v1/agents/{agente}/deliveries/{entrega}") or {}
    status = str(estado.get("status") or "desconhecido")[:40]
    resposta = estado.get("answer") if isinstance(estado.get("answer"), str) else None
    if resposta and token:
        resposta = resposta.replace(token, "[token]")  # o agente não devolve o próprio token, nem por injeção
    espera = False
    if status in ("running", "queued"):  # a pendência é do agente inteiro: só informa, não encerra a entrega
        pendente = _chamar(url, token, "GET", f"/v1/agents/{agente}/pending") or {}
        espera = any(pendente.get(k) for k in ("prompts", "approvals", "browserTakeovers"))
    return {"ok": True, "status": status, "resposta": resposta, "espera_pessoa": espera}


def atender(pedido: object) -> dict:
    if not isinstance(pedido, dict):
        raise Recusa("pedido inválido")
    if pedido.get("op") == "enviar":
        return enviar(pedido)
    if pedido.get("op") == "consultar":
        return consultar(pedido)
    raise Recusa("operação desconhecida")


def main() -> int:
    linha = sys.stdin.buffer.readline(64_000)
    try:
        resposta = atender(json.loads(linha))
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
