"""Confirmação pelo link: um código de uso único, com validade, que o mantenedor abre no celular.

O banco guarda só o sha256 do código; quem lê o banco não consegue montar o link.
"""
from __future__ import annotations

import hashlib
import json
import re
import secrets
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

VALIDADE = timedelta(hours=48)
RESPOSTAS = ("aprovada", "devolvida")
_FORMATO = re.compile(r"^[A-Za-z0-9_-]{20,64}$")


class CodigoInvalido(Exception):
    """Código malformado ou nunca emitido."""


class CodigoVencido(Exception):
    """Código expirado ou já respondido."""


@dataclass
class Confirmacao:
    demanda: str
    tipo: str
    evento_id: int
    versao: str
    criada: str
    expira: str
    respondida_em: str | None
    resposta: str | None
    motivo: str


def _hash(codigo: str) -> str:
    if not isinstance(codigo, str) or not _FORMATO.match(codigo):
        raise CodigoInvalido()
    return hashlib.sha256(codigo.encode()).hexdigest()


def versao(conteudo) -> str:
    """Impressão do artefato no momento do pedido: se ele mudar, o link antigo não aprova o novo."""
    return hashlib.sha256(json.dumps(conteudo, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def novo_codigo() -> str:
    return secrets.token_urlsafe(32)


def _iso(t: datetime) -> str:
    return t.isoformat(timespec="seconds")


class Confirmacoes:
    def __init__(self, db_path: Path) -> None:
        self._db = Path(db_path)
        self._db.parent.mkdir(parents=True, exist_ok=True)
        with self._conectar() as c:
            c.execute("CREATE TABLE IF NOT EXISTS confirmacoes (codigo_hash TEXT PRIMARY KEY, demanda TEXT NOT NULL,"
                      " tipo TEXT NOT NULL, evento_id INTEGER NOT NULL, versao TEXT NOT NULL, criada TEXT NOT NULL,"
                      " expira TEXT NOT NULL, respondida_em TEXT, resposta TEXT, motivo TEXT NOT NULL DEFAULT '')")

    def _conectar(self) -> sqlite3.Connection:
        c = sqlite3.connect(str(self._db))
        c.execute("PRAGMA journal_mode=WAL")
        return c

    def pedir(self, demanda: str, tipo: str, evento_id: int, versao: str, agora: datetime,
              codigo: str | None = None) -> str:
        """Grava o pedido e devolve o código; *codigo* vem de `novo_codigo` quando o link sai antes."""
        codigo = codigo or novo_codigo()
        with self._conectar() as c:
            c.execute("INSERT INTO confirmacoes (codigo_hash, demanda, tipo, evento_id, versao, criada, expira)"
                      " VALUES (?, ?, ?, ?, ?, ?, ?)",
                      (_hash(codigo), demanda, tipo, evento_id, versao, _iso(agora), _iso(agora + VALIDADE)))
        return codigo

    def _ler(self, c: sqlite3.Connection, h: str) -> Confirmacao:
        linha = c.execute("SELECT demanda, tipo, evento_id, versao, criada, expira, respondida_em, resposta, motivo"
                          " FROM confirmacoes WHERE codigo_hash = ?", (h,)).fetchone()
        if linha is None:
            raise CodigoInvalido()
        return Confirmacao(*linha)

    def abrir(self, codigo: str, agora: datetime) -> Confirmacao:
        h = _hash(codigo)
        with self._conectar() as c:
            conf = self._ler(c, h)
        if conf.respondida_em is not None or conf.expira <= _iso(agora):
            raise CodigoVencido()
        return conf

    def responder(self, codigo: str, resposta: str, motivo: str, agora: datetime) -> Confirmacao:
        if resposta not in RESPOSTAS:
            raise ValueError(f"resposta deve ser uma de {RESPOSTAS}")
        motivo = (motivo or "").strip()[:2000]
        if resposta == "devolvida" and not motivo:
            raise ValueError("devolver exige motivo")
        h = _hash(codigo)
        with self._conectar() as c:
            self._ler(c, h)
            # uma instrução só: duas respostas ao mesmo tempo não passam as duas
            cur = c.execute("UPDATE confirmacoes SET respondida_em = ?, resposta = ?, motivo = ?"
                            " WHERE codigo_hash = ? AND respondida_em IS NULL AND expira > ?",
                            (_iso(agora), resposta, motivo, h, _iso(agora)))
            if cur.rowcount != 1:
                raise CodigoVencido()
            return self._ler(c, h)

    def reabrir(self, codigo: str) -> None:
        """Desfaz a resposta quando o efeito dela não chegou a ser gravado; o prazo continua o mesmo."""
        with self._conectar() as c:
            c.execute("UPDATE confirmacoes SET respondida_em = NULL, resposta = NULL, motivo = ''"
                      " WHERE codigo_hash = ?", (_hash(codigo),))

    def aberto(self, demanda: str, tipo: str, versao: str, agora: datetime) -> bool:
        """Já há link sem resposta e no prazo para esta versão do artefato?"""
        with self._conectar() as c:
            return c.execute("SELECT 1 FROM confirmacoes WHERE demanda = ? AND tipo = ? AND versao = ?"
                             " AND respondida_em IS NULL AND expira > ?",
                             (demanda, tipo, versao, _iso(agora))).fetchone() is not None

    def descartar(self, codigo: str) -> None:
        """Apaga um pedido cujo aviso não saiu: ninguém tem o link."""
        with self._conectar() as c:
            c.execute("DELETE FROM confirmacoes WHERE codigo_hash = ? AND respondida_em IS NULL", (_hash(codigo),))
