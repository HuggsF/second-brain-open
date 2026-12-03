"""Outbox: a intenção do efeito é gravada na transação de quem decide; a entrega acontece depois, fora dela.

Cada intenção diz como pode ser entregue:
- `no_maximo_uma`: o destino não aceita chave de idempotência (Telegram). Antes de chamar, a intenção vai para
  `entregando`; se o processo cai ali, ela vira `incerto` e nunca sai de novo.
- `pelo_menos_uma`: o destino aceita a chave. Queda ou resposta perdida: volta para `pendente` e sai de novo
  com a mesma chave.
"""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

from core.nucleo import banco

ENTREGAS = ("no_maximo_uma", "pelo_menos_uma")
AVISO = "aviso.telegram"  # efeito que o despachante entrega
MAX_TENTATIVAS = 20


class NaoSaiu(Exception):
    """O efeito não chegou a sair: pode tentar de novo."""


class TalvezSaiu(Exception):
    """O pedido chegou ao destino, mas a resposta se perdeu."""


@dataclass
class Intencao:
    id: int
    execucao_id: Optional[int]
    efeito: str
    chave: str
    entrega: str
    status: str
    tentativas: int
    dados: dict


def _iso(t: datetime) -> str:
    return t.isoformat(timespec="seconds")


def enfileirar(c: sqlite3.Connection, efeito: str, chave: str, entrega: str, dados: dict, agora: datetime,
               execucao_id: Optional[int] = None) -> int:
    """Dentro da transação de quem chama. A mesma chave não gera segunda intenção."""
    if entrega not in ENTREGAS:
        raise ValueError(f"entrega deve ser uma de {ENTREGAS}")
    c.execute("INSERT OR IGNORE INTO outbox (execucao_id, efeito, chave, entrega, dados, criada, atualizada)"
              " VALUES (?, ?, ?, ?, ?, ?, ?)",
              (execucao_id, efeito, chave, entrega, json.dumps(dados, sort_keys=True), _iso(agora), _iso(agora)))
    return int(c.execute("SELECT id FROM outbox WHERE chave = ?", (chave,)).fetchone()[0])


class Outbox:
    def __init__(self, db_path: Path) -> None:
        self._db = Path(db_path)
        banco.preparar(self._db)

    def _status(self, id: int, status: str, agora: datetime, erro: str = "", tentou: bool = False,
                de: Optional[str] = None) -> bool:
        c = banco.conectar(self._db)
        try:
            with c:
                sql = "UPDATE outbox SET status = ?, atualizada = ?, erro = ?"
                sql += ", tentativas = tentativas + 1" if tentou else ""
                sql += " WHERE id = ?" + (" AND status = ?" if de else "")
                args = [status, _iso(agora), erro[:300], id] + ([de] if de else [])
                return c.execute(sql, args).rowcount == 1
        finally:
            c.close()

    def listar(self, status: Optional[str] = None) -> list[Intencao]:
        c = banco.conectar(self._db)
        try:
            sql = "SELECT id, execucao_id, efeito, chave, entrega, status, tentativas, dados FROM outbox"
            linhas = c.execute(sql + (" WHERE status = ?" if status else "") + " ORDER BY id",
                               (status,) if status else ()).fetchall()
        finally:
            c.close()
        return [Intencao(*r[:7], json.loads(r[7])) for r in linhas]

    def recuperar(self, agora: datetime) -> int:
        """Intenções que ficaram `entregando` numa queda.

        shortcut: supõe um entregador por banco (o serviço do despachante); com dois, um marcaria a entrega do
        outro como incerta. Trocar por lease na intenção se um dia houver mais de um.
        """
        c = banco.conectar(self._db)
        try:
            with c:
                n = c.execute("UPDATE outbox SET status = 'incerto', atualizada = ?, erro = 'queda durante a entrega'"
                              " WHERE status = 'entregando' AND entrega = 'no_maximo_uma'", (_iso(agora),)).rowcount
                n += c.execute("UPDATE outbox SET status = 'pendente', atualizada = ? WHERE status = 'entregando'"
                               " AND entrega = 'pelo_menos_uma'", (_iso(agora),)).rowcount
                return n
        finally:
            c.close()

    def entregar(self, entregadores: dict[str, Callable[[Intencao], None]], agora: datetime,
                 relatar: Callable[[str], None] = lambda m: None, limite: int = 50) -> int:
        """Entrega as pendentes; devolve quantas saíram."""
        self.recuperar(agora)
        saidas = 0
        for it in self.listar("pendente")[:limite]:
            entregador = entregadores.get(it.efeito)
            if entregador is None:
                relatar(f"outbox {it.id}: nenhum entregador para {it.efeito}")
                continue
            if not self._status(it.id, "entregando", agora, de="pendente"):
                continue
            try:
                entregador(it)
            except NaoSaiu as exc:
                final = "falhou" if it.tentativas + 1 >= MAX_TENTATIVAS else "pendente"
                self._status(it.id, final, agora, str(exc), tentou=True)
                relatar(f"outbox {it.id} ({it.efeito}): não saiu, {'desisto' if final == 'falhou' else 'tento de novo'} ({exc})")
                continue
            except Exception as exc:  # TalvezSaiu ou erro inesperado depois de chamar
                incerto = it.entrega == "no_maximo_uma"
                self._status(it.id, "incerto" if incerto else "pendente", agora, type(exc).__name__, tentou=True)
                relatar(f"outbox {it.id} ({it.efeito}): talvez tenha saído; "
                        f"{'não repito' if incerto else 'repito com a mesma chave'} ({type(exc).__name__})")
                continue
            self._status(it.id, "entregue", agora, tentou=True)
            saidas += 1
        return saidas
