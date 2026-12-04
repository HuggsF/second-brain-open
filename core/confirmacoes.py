"""Confirmação pelo link: um código de uso único, com validade, que o mantenedor abre no celular.

O banco guarda só o sha256 do código; quem lê o banco não consegue montar o link.
"""
from __future__ import annotations

import hashlib
import json
import re
import secrets
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Iterator

from core.nucleo import banco

VALIDADE = timedelta(hours=48)
RESPOSTAS = ("aprovada", "devolvida", "recusada")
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
    id: int = 0
    execucao_id: int | None = None
    descricao: str = ""
    custo_reservado: float = 0.0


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
        banco.preparar(self._db)

    @contextmanager
    def _conectar(self) -> Iterator[sqlite3.Connection]:
        """Uma transação numa conexão que fecha ao sair: o `with` do sqlite3 só confirma, não fecha."""
        c = sqlite3.connect(str(self._db), timeout=10)
        try:
            c.execute("PRAGMA journal_mode=WAL")
            with c:
                yield c
        finally:
            c.close()

    def pedir(self, demanda: str, tipo: str, evento_id: int, versao: str, agora: datetime,
              codigo: str | None = None) -> str:
        """Grava o pedido e devolve o código; *codigo* vem de `novo_codigo` quando o link sai antes."""
        codigo = codigo or novo_codigo()
        with self._conectar() as c:
            c.execute("INSERT INTO aprovacoes (codigo_hash, demanda, tipo, evento_id, versao, criada, expira)"
                      " VALUES (?, ?, ?, ?, ?, ?, ?)",
                      (_hash(codigo), demanda, tipo, evento_id, versao, _iso(agora), _iso(agora + VALIDADE)))
        return codigo

    @staticmethod
    def pedir_em(c: sqlite3.Connection, demanda: str, tipo: str, evento_id: int | None, versao: str, agora: datetime,
                 execucao_id: int | None = None, efeito: str = "") -> int:
        """Pedido sem código, na transação de quem chama; o código nasce na entrega (`armar`)."""
        cur = c.execute("INSERT INTO aprovacoes (demanda, tipo, evento_id, versao, criada, expira, execucao_id, efeito)"
                        " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                        (demanda, tipo, evento_id, versao, _iso(agora), _iso(agora + VALIDADE), execucao_id, efeito))
        return int(cur.lastrowid)

    @staticmethod
    def pedir_acao(c: sqlite3.Connection, descricao: str, agora: datetime, execucao_id: int | None = None,
                   demanda: str = "", efeito: str = "", custo: float = 0.0) -> int:
        """Pedido de ok para uma ação (passo pago, envio externo, retomada depois de queda)."""
        descricao = (descricao or "").strip()[:500]
        if not descricao:
            raise ValueError("o pedido precisa dizer o que será feito")
        cur = c.execute("INSERT INTO aprovacoes (demanda, tipo, execucao_id, versao, efeito, custo_reservado, criada,"
                        " expira, descricao) VALUES (?, 'acao', ?, ?, ?, ?, ?, ?, ?)",
                        (demanda, execucao_id, versao(descricao), efeito, custo, _iso(agora), _iso(agora + VALIDADE),
                         descricao))
        return int(cur.lastrowid)

    def situacao(self, id: int) -> tuple[str | None, str]:
        """(resposta, expira) de um pedido, por id; resposta None enquanto ninguém respondeu."""
        with self._conectar() as c:
            linha = c.execute("SELECT resposta, expira FROM aprovacoes WHERE id = ?", (id,)).fetchone()
        if linha is None:
            raise KeyError(id)
        return linha[0], linha[1]

    def armar(self, id: int, agora: datetime) -> str:
        """Gera o código de um pedido ainda sem link; um código por pedido."""
        codigo = novo_codigo()
        with self._conectar() as c:
            cur = c.execute("UPDATE aprovacoes SET codigo_hash = ? WHERE id = ? AND codigo_hash IS NULL"
                            " AND respondida_em IS NULL AND expira > ?", (_hash(codigo), id, _iso(agora)))
        if cur.rowcount != 1:
            raise CodigoVencido()
        return codigo

    def desarmar(self, id: int) -> None:
        """O aviso não saiu: o código some e a próxima entrega gera outro."""
        with self._conectar() as c:
            c.execute("UPDATE aprovacoes SET codigo_hash = NULL WHERE id = ? AND respondida_em IS NULL", (id,))

    def _ler(self, c: sqlite3.Connection, h: str) -> Confirmacao:
        linha = c.execute("SELECT demanda, tipo, evento_id, versao, criada, expira, respondida_em, resposta, motivo,"
                          " id, execucao_id, descricao, custo_reservado FROM aprovacoes WHERE codigo_hash = ?",
                          (h,)).fetchone()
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
        with self._conectar() as c:
            return self.responder_em(c, codigo, resposta, motivo, agora)

    @classmethod
    def responder_em(cls, c: sqlite3.Connection, codigo: str, resposta: str, motivo: str,
                     agora: datetime) -> Confirmacao:
        """Na transação de quem chama, para a resposta e o efeito dela gravarem juntos."""
        h = _hash(codigo)
        cls._ler(None, c, h)
        # uma instrução só: duas respostas ao mesmo tempo não passam as duas
        cur = c.execute("UPDATE aprovacoes SET respondida_em = ?, resposta = ?, motivo = ?"
                        " WHERE codigo_hash = ? AND respondida_em IS NULL AND expira > ?",
                        (_iso(agora), resposta, motivo, h, _iso(agora)))
        if cur.rowcount != 1:
            raise CodigoVencido()
        return cls._ler(None, c, h)

    def reabrir(self, codigo: str) -> None:
        """Desfaz a resposta quando o efeito dela não chegou a ser gravado; o prazo continua o mesmo."""
        with self._conectar() as c:
            c.execute("UPDATE aprovacoes SET respondida_em = NULL, resposta = NULL, motivo = ''"
                      " WHERE codigo_hash = ?", (_hash(codigo),))

    def aberto(self, demanda: str, tipo: str, versao: str, agora: datetime) -> bool:
        """Já há link sem resposta e no prazo para esta versão do artefato?"""
        with self._conectar() as c:
            return c.execute("SELECT 1 FROM aprovacoes WHERE demanda = ? AND tipo = ? AND versao = ?"
                             " AND respondida_em IS NULL AND expira > ?",
                             (demanda, tipo, versao, _iso(agora))).fetchone() is not None

    def descartar(self, codigo: str) -> None:
        """Apaga um pedido cujo aviso não saiu: ninguém tem o link."""
        with self._conectar() as c:
            c.execute("DELETE FROM aprovacoes WHERE codigo_hash = ? AND respondida_em IS NULL", (_hash(codigo),))
