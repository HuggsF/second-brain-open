"""Execuções: estado, checkpoint e lease, com cada mudança de estado gravada em `transicoes` na mesma transação.

`efeitos(conexao)` deixa quem chama enfileirar intenções na outbox e mexer em reservas dentro dessa transação:
ou tudo fica gravado, ou nada.
"""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum
from pathlib import Path
from typing import Callable, Optional

from core import pulsos
from core.nucleo import banco


class Estado(str, Enum):
    RECEBIDA = "recebida"
    TRIADA = "triada"
    EM_EXECUCAO = "em_execucao"
    AGUARDANDO_APROVACAO = "aguardando_aprovacao"
    CONCLUIDA = "concluida"
    RECUSADA = "recusada"
    EXPIRADA = "expirada"
    FALHOU = "falhou"


E = Estado
TRANSICOES: dict[Estado, frozenset[Estado]] = {
    E.RECEBIDA: frozenset({E.TRIADA, E.RECUSADA, E.EXPIRADA, E.FALHOU}),
    E.TRIADA: frozenset({E.EM_EXECUCAO, E.RECUSADA, E.EXPIRADA, E.FALHOU}),
    E.EM_EXECUCAO: frozenset({E.AGUARDANDO_APROVACAO, E.CONCLUIDA, E.FALHOU}),
    E.AGUARDANDO_APROVACAO: frozenset({E.EM_EXECUCAO, E.RECUSADA, E.EXPIRADA}),
    E.CONCLUIDA: frozenset(), E.RECUSADA: frozenset(), E.EXPIRADA: frozenset(), E.FALHOU: frozenset(),
}
TERMINAIS = frozenset(e for e, saidas in TRANSICOES.items() if not saidas)
# o motor renova o lease enquanto o passo roda (`renovar`); vencido, outra instância pode tomar
LEASE = timedelta(minutes=15)


class TransicaoInvalida(Exception):
    pass


class LeasePerdido(Exception):
    """Outra instância tomou a execução (ou o lease venceu): quem perdeu não grava nada."""


@dataclass
class Execucao:
    id: int
    tipo: str
    demanda: str
    estado: Estado
    checkpoint: dict
    dono: str
    lease_ate: str
    motivo: str


def _iso(t: datetime) -> str:
    return t.isoformat(timespec="seconds")


class Execucoes:
    def __init__(self, db_path: Path) -> None:
        self._db = Path(db_path)
        banco.preparar(self._db)

    def _ler(self, c: sqlite3.Connection, id: int) -> Execucao:
        linha = c.execute("SELECT id, tipo, demanda, estado, checkpoint, dono, lease_ate, motivo FROM execucoes"
                          " WHERE id = ?", (id,)).fetchone()
        if linha is None:
            raise KeyError(id)
        i, t, d, e, cp, dono, lease, motivo = linha
        return Execucao(i, t, d, Estado(e), json.loads(cp), dono, lease, motivo)

    def ler(self, id: int) -> Execucao:
        c = banco.conectar(self._db)
        try:
            return self._ler(c, id)
        finally:
            c.close()

    def criar(self, tipo: str, agora: datetime, demanda: str = "", quem: str = "sistema",
              estado: Estado = Estado.TRIADA, checkpoint: Optional[dict] = None) -> int:
        """Nasce `recebida`; com *estado* triada, a passagem já fica gravada."""
        c = banco.conectar(self._db)
        try:
            with c:
                cur = c.execute("INSERT INTO execucoes (tipo, demanda, estado, checkpoint, criada, atualizada)"
                                " VALUES (?, ?, 'recebida', ?, ?, ?)",
                                (tipo, demanda, json.dumps(checkpoint or {}), _iso(agora), _iso(agora)))
                id = int(cur.lastrowid)
                if estado != Estado.RECEBIDA:
                    self._mudar(c, id, Estado.RECEBIDA, estado, quem, agora, "")
            return id
        finally:
            c.close()

    def _mudar(self, c, id, de: Estado, para: Estado, quem, agora, motivo) -> None:
        if para not in TRANSICOES[de]:
            raise TransicaoInvalida(f"{de.value} -> {para.value}")
        cur = c.execute("UPDATE execucoes SET estado = ?, atualizada = ?, motivo = ? WHERE id = ? AND estado = ?",
                        (para.value, _iso(agora), motivo, id, de.value))
        if cur.rowcount != 1:
            raise TransicaoInvalida(f"execução {id} não está mais em {de.value}")
        c.execute("INSERT INTO transicoes (execucao_id, de, para, quando, quem, motivo) VALUES (?, ?, ?, ?, ?, ?)",
                  (id, de.value, para.value, _iso(agora), quem, motivo))

    def _conferir_dono(self, ex: Execucao, dono: Optional[str], agora: datetime) -> None:
        if dono is not None and (ex.dono != dono or ex.lease_ate <= _iso(agora)):
            raise LeasePerdido(f"execução {ex.id}")

    def mudar(self, id: int, para: Estado, quem: str, agora: datetime, motivo: str = "",
              checkpoint: Optional[dict] = None, dono: Optional[str] = None,
              efeitos: Optional[Callable[[sqlite3.Connection], None]] = None,
              checkpoint_lido: Optional[dict] = None) -> Execucao:
        """Transição (e checkpoint, e efeitos) numa transação só. Com *dono*, exige o lease vivo.

        Com *checkpoint_lido*, recusa se a execução mudou desde aquela leitura (outra parada, outra resposta).
        """
        c, espera = banco.conectar(self._db), 0.0
        try:
            with c:
                espera = pulsos.comecar(c)
                ex = self._ler(c, id)
                self._conferir_dono(ex, dono, agora)
                if checkpoint_lido is not None and ex.checkpoint != checkpoint_lido:
                    raise TransicaoInvalida(f"execução {id} mudou desde a leitura")
                self._mudar(c, id, ex.estado, para, quem, agora, motivo)
                if checkpoint is not None:
                    c.execute("UPDATE execucoes SET checkpoint = ? WHERE id = ?", (json.dumps(checkpoint), id))
                if para in TERMINAIS or para == Estado.AGUARDANDO_APROVACAO:
                    c.execute("UPDATE execucoes SET dono = '', lease_ate = '' WHERE id = ?", (id,))
                if efeitos:
                    efeitos(c)
                return self._ler(c, id)
        finally:
            c.close()
            pulsos.anotar_espera(self._db, "nucleo", agora, espera)  # fora da transação

    def salvar(self, id: int, dono: str, checkpoint: dict, agora: datetime,
               efeitos: Optional[Callable[[sqlite3.Connection], None]] = None, lease: timedelta = LEASE) -> None:
        """Checkpoint sem mudar de estado, e o lease renovado, na mesma transação dos efeitos."""
        c, espera = banco.conectar(self._db), 0.0
        try:
            with c:
                espera = pulsos.comecar(c)
                ex = self._ler(c, id)
                self._conferir_dono(ex, dono, agora)
                c.execute("UPDATE execucoes SET checkpoint = ?, lease_ate = ?, atualizada = ? WHERE id = ?",
                          (json.dumps(checkpoint), _iso(agora + lease), _iso(agora), id))
                if efeitos:
                    efeitos(c)
        finally:
            c.close()
            pulsos.anotar_espera(self._db, "nucleo", agora, espera)  # fora da transação

    def renovar(self, id: int, dono: str, agora: datetime, lease: timedelta = LEASE) -> None:
        """Estende o lease de quem ainda o tem; LeasePerdido se é outro dono ou se já venceu."""
        c, espera = banco.conectar(self._db), 0.0
        try:
            with c:
                espera = pulsos.comecar(c)
                self._conferir_dono(self._ler(c, id), dono, agora)
                c.execute("UPDATE execucoes SET lease_ate = ? WHERE id = ?", (_iso(agora + lease), id))
        finally:
            c.close()
            pulsos.anotar_espera(self._db, "nucleo", agora, espera)  # fora da transação

    def soltar(self, id: int, dono: str) -> None:
        """Devolve o lease de quem o tem (pausa, por exemplo): outra instância pode tomar logo."""
        c = banco.conectar(self._db)
        try:
            with c:
                c.execute("UPDATE execucoes SET dono = '', lease_ate = '' WHERE id = ? AND dono = ?", (id, dono))
        finally:
            c.close()

    def tomar(self, dono: str, agora: datetime, lease: timedelta = LEASE, id: Optional[int] = None,
              tipos: Optional[set[str]] = None) -> Optional[Execucao]:
        """Toma uma execução triada ou em execução cujo lease venceu; triada passa a em execução."""
        c, espera = banco.conectar(self._db), 0.0
        try:
            with c:
                espera = pulsos.comecar(c)
                sql = ("SELECT id, tipo FROM execucoes WHERE estado IN ('triada', 'em_execucao')"
                       " AND (lease_ate = '' OR lease_ate <= ?)")
                args: list = [_iso(agora)]
                if id is not None:
                    sql += " AND id = ?"
                    args.append(id)
                linhas = c.execute(sql + " ORDER BY id", args).fetchall()
                escolhida = next((i for i, t in linhas if tipos is None or t in tipos), None)
                if escolhida is None:
                    return None
                c.execute("UPDATE execucoes SET dono = ?, lease_ate = ?, atualizada = ? WHERE id = ?",
                          (dono, _iso(agora + lease), _iso(agora), escolhida))
                ex = self._ler(c, escolhida)
                if ex.estado == Estado.TRIADA:
                    self._mudar(c, escolhida, Estado.TRIADA, Estado.EM_EXECUCAO, dono, agora, "")
                return self._ler(c, escolhida)
        finally:
            c.close()
            pulsos.anotar_espera(self._db, "nucleo", agora, espera)  # fora da transação

    def listar(self, limite: int = 50) -> list[tuple[Execucao, str, str]]:
        """As mais recentes primeiro, com (criada, atualizada)."""
        c = banco.conectar(self._db)
        try:
            ids = c.execute("SELECT id, criada, atualizada FROM execucoes ORDER BY id DESC LIMIT ?", (limite,)).fetchall()
            return [(self._ler(c, i), criada, atualizada) for i, criada, atualizada in ids]
        finally:
            c.close()

    def transicoes(self, id: int) -> list[tuple[str, str, str]]:
        c = banco.conectar(self._db)
        try:
            return [tuple(r) for r in c.execute(
                "SELECT de, para, quem FROM transicoes WHERE execucao_id = ? ORDER BY id", (id,))]
        finally:
            c.close()
