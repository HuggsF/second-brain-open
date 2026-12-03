"""Interruptor de pausa: com ele ligado, nada novo roda (o motor para entre passos; o agente não toma execução).

O mantenedor liga e desliga pelo Telegram (`/pausar`, `/retomar`); cada mudança vira um evento sem demanda.
"""
from __future__ import annotations

import re
import sqlite3
from datetime import datetime
from pathlib import Path

from core.eventos import registrar_em
from core.nucleo import banco

NOME = "tudo"
COMANDOS = frozenset({"/pausar", "/retomar", "/estado"})  # a ponte trata, sem ir ao agente


def comando(texto: str) -> str:
    """`/pausar`, `/retomar` ou `/estado` (com ou sem @nome do bot); vazio se a mensagem não é só um comando."""
    m = re.fullmatch(r"(/\w+)(@\w+)?", re.sub(r"\s+", " ", (texto or "").strip().lower()))
    return m.group(1) if m and m.group(1) in COMANDOS else ""


def _iso(t: datetime) -> str:
    return t.isoformat(timespec="seconds")


def _mudar_em(c: sqlite3.Connection, ligado: bool, quem: str, agora: datetime) -> bool:
    linha = c.execute("SELECT ligado FROM interruptores WHERE nome = ?", (NOME,)).fetchone()
    if bool(linha and linha[0]) == ligado:
        return False
    c.execute("INSERT INTO interruptores (nome, ligado, quando, quem) VALUES (?, ?, ?, ?) ON CONFLICT(nome)"
              " DO UPDATE SET ligado = excluded.ligado, quando = excluded.quando, quem = excluded.quem",
              (NOME, int(ligado), _iso(agora), quem))
    registrar_em(c, "", "sistema.pausado" if ligado else "sistema.retomado", quem, agora=agora)
    return True


def pausar_em(c: sqlite3.Connection, quem: str, agora: datetime) -> bool:
    """Na transação de quem chama; True se mudou."""
    return _mudar_em(c, True, quem, agora)


def retomar_em(c: sqlite3.Connection, quem: str, agora: datetime) -> bool:
    return _mudar_em(c, False, quem, agora)


def _numa_transacao(db_path: Path, f, quem: str, agora: datetime) -> bool:
    banco.preparar(db_path)
    c = banco.conectar(db_path)
    try:
        with c:
            c.execute("BEGIN IMMEDIATE")
            return f(c, quem, agora)
    finally:
        c.close()


def pausar(db_path: Path, quem: str, agora: datetime) -> bool:
    return _numa_transacao(db_path, pausar_em, quem, agora)


def retomar(db_path: Path, quem: str, agora: datetime) -> bool:
    return _numa_transacao(db_path, retomar_em, quem, agora)


def estado(db_path: Path) -> tuple[bool, str, str]:
    """(pausado, quando, quem) da última mudança; (False, "", "") se nunca foi pausado."""
    c = banco.conectar(db_path)
    try:
        linha = c.execute("SELECT ligado, quando, quem FROM interruptores WHERE nome = ?", (NOME,)).fetchone()
    except sqlite3.OperationalError as exc:
        if "no such table" not in str(exc):
            raise  # outro erro não pode virar "não pausado"
        return False, "", ""
    finally:
        c.close()
    return (bool(linha[0]), linha[1], linha[2]) if linha else (False, "", "")


def pausado(db_path: Path) -> bool:
    return estado(db_path)[0]
