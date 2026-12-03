"""Ponte Telegram → OpenBot: o que o mantenedor escreve ao bot vai ao agente do OpenBot, e a resposta volta.

A resposta sai sem pedido de ok (pedido do mantenedor, 2026-12-03) pela outbox, uma vez por mensagem, e só quando faz
sentido: vazia, eco da própria mensagem ou igual à última resposta enviada não sai. O OpenBot roda como o usuário
`openbot`; a ponte fala com ele só por um relay num socket Unix (`deploy/openbot_relay.py`), sem ver o token dele.
"""
from __future__ import annotations

import json
import re
import socket
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from core import coletores
from core.briefing import EFEITO_TEXTO
from core.nucleo import banco, outbox

MAX_RESPOSTA = 3500
MAX_TENTATIVAS = 3
ESPERA_RELAY_S = 330
_INICIO = "ponte-inicio"
_TABELA = ("CREATE TABLE IF NOT EXISTS ponte (id_externo TEXT PRIMARY KEY, estado TEXT NOT NULL,"
           " tentativas INTEGER NOT NULL DEFAULT 0, resposta TEXT, atualizada TEXT NOT NULL)")
PEDIDO = ("Mensagem do Hugo pelo Telegram. Responda em português, curto, como resposta de chat; a sua resposta "
          "volta para o Telegram dele.\n\n{texto}")


class PonteFalhou(Exception):
    """O agente não respondeu agora; a mensagem fica pendente e é tentada de novo."""


def _normal(texto: str) -> str:
    return re.sub(r"\s+", " ", (texto or "").strip().lower())


def iniciar(db_path: Path, agora: datetime) -> None:
    """Marca desde quando a ponte responde: o que foi coletado antes não vira pergunta ao agente."""
    coletores.preparar(db_path)
    c = banco.conectar(db_path)
    try:
        with c:
            c.execute(_TABELA)
            c.execute("INSERT OR IGNORE INTO posicoes (consumidor, evento_id) VALUES (?, ?)",
                      (_INICIO, int(agora.timestamp())))
    finally:
        c.close()


def _pendentes(c) -> list[tuple[str, str]]:
    inicio = c.execute("SELECT evento_id FROM posicoes WHERE consumidor = ?", (_INICIO,)).fetchone()
    if not inicio:
        return []
    return c.execute(
        "SELECT k.id_externo, k.texto FROM coletas k LEFT JOIN ponte p ON p.id_externo = k.id_externo"
        " WHERE k.fonte = 'telegram' AND k.quando >= ? AND (p.estado IS NULL OR p.estado = 'pendente')"
        " ORDER BY k.quando, k.id", (coletores._iso(datetime.fromtimestamp(inicio[0], timezone.utc)),)).fetchall()


def processar(db_path: Path, perguntar: Callable[[str, str], str], agora: datetime) -> dict[str, str]:
    """Leva cada mensagem nova ao agente; devolve {id_externo: estado} do que foi tratado nesta volta."""
    c = banco.conectar(db_path)
    try:
        with c:
            c.execute(_TABELA)
        feitas = {}
        for id_externo, texto in _pendentes(c):
            chat, _, mid = id_externo.partition(":")
            try:
                resposta = perguntar(PEDIDO.format(texto=texto), f"tg-{chat}-{mid}")
            except PonteFalhou:
                with c:
                    c.execute("INSERT INTO ponte (id_externo, estado, tentativas, atualizada) VALUES (?, 'pendente', 1, ?)"
                              " ON CONFLICT(id_externo) DO UPDATE SET tentativas = tentativas + 1,"
                              " atualizada = excluded.atualizada", (id_externo, agora.isoformat()))
                    c.execute("UPDATE ponte SET estado = 'falhou' WHERE id_externo = ? AND tentativas >= ?",
                              (id_externo, MAX_TENTATIVAS))
                    feitas[id_externo] = c.execute("SELECT estado FROM ponte WHERE id_externo = ?",
                                                   (id_externo,)).fetchone()[0]
                continue
            resposta = (resposta or "").strip()[:MAX_RESPOSTA]
            with c:
                c.execute("BEGIN IMMEDIATE")
                anterior = c.execute("SELECT resposta FROM ponte WHERE estado = 'enviada' ORDER BY atualizada DESC,"
                                     " rowid DESC LIMIT 1").fetchone()
                if not resposta:
                    estado = "vazia"
                elif _normal(resposta) in (_normal(texto), _normal(anterior[0] if anterior else "")):
                    estado = "repetida"  # eco da mensagem ou a mesma resposta de antes: não manda de novo
                else:
                    estado = "enviada"
                    outbox.enfileirar(c, EFEITO_TEXTO, f"ponte:{id_externo}", "no_maximo_uma", {"texto": resposta},
                                      agora)
                c.execute("INSERT INTO ponte (id_externo, estado, resposta, atualizada) VALUES (?, ?, ?, ?)"
                          " ON CONFLICT(id_externo) DO UPDATE SET estado = excluded.estado,"
                          " resposta = excluded.resposta, atualizada = excluded.atualizada",
                          (id_externo, estado, resposta, agora.isoformat()))
            feitas[id_externo] = estado
        return feitas
    finally:
        c.close()


def perguntar_ao_relay(caminho: str, espera_s: int = ESPERA_RELAY_S) -> Callable[[str, str], str]:
    """Cliente do relay: uma linha JSON {texto, id} vai, uma linha JSON {ok, resposta|erro} volta."""
    def perguntar(texto: str, id: str) -> str:
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
                s.settimeout(espera_s)
                s.connect(caminho)
                s.sendall(json.dumps({"texto": texto, "id": id}, ensure_ascii=False).encode("utf-8") + b"\n")
                dados = b""
                while not dados.endswith(b"\n") and len(dados) < 1_000_000:
                    parte = s.recv(65536)
                    if not parte:
                        break
                    dados += parte
        except (OSError, AttributeError) as exc:  # AttributeError: plataforma sem AF_UNIX
            raise PonteFalhou(f"relay do OpenBot fora de alcance ({type(exc).__name__})") from None
        try:
            corpo = json.loads(dados)
        except ValueError:
            raise PonteFalhou("o relay respondeu algo que não é JSON") from None
        if not isinstance(corpo, dict) or corpo.get("ok") is not True or not isinstance(corpo.get("resposta"), str):
            erro = corpo.get("erro") if isinstance(corpo, dict) else None
            raise PonteFalhou(f"o agente não respondeu: {str(erro or 'sem detalhe')[:200]}")
        return corpo["resposta"]
    return perguntar
