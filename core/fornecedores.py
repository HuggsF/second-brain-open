"""Chamados de um fornecedor (hoje só o manual) e a ingestão de um chamado como demanda."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol

from core import metadados
from core.demand_lifecycle import DemandLifecycleService
from core.nucleo import banco

ESTADOS = ("aberto", "em_andamento", "resolvido", "fechado")
_SAIDAS = {"aberto": {"em_andamento", "fechado"}, "em_andamento": {"resolvido", "fechado"},
           "resolvido": {"em_andamento", "fechado"}, "fechado": set()}
_CHAMADO = ("id", "fornecedor", "titulo", "estado", "projeto", "demanda", "criado", "atualizado", "quem")


class TransicaoInvalida(Exception):
    """Mudança de estado fora do caminho permitido (409)."""


class ChamadoInexistente(KeyError):
    pass


class JaIngerido(Exception):
    """O chamado já virou demanda (409)."""


class Fornecedor(Protocol):
    nome: str

    def listar(self) -> list[dict]: ...

    def ler(self, id: str) -> dict: ...


def _iso(agora: datetime) -> str:
    return agora.astimezone(timezone.utc).isoformat()


def _rodar(db: Path, sql: str, args: tuple = ()) -> list[tuple]:
    banco.preparar(db)
    c = banco.conectar(db)
    try:
        return c.execute(sql, args).fetchall()
    finally:
        c.close()


def _evento(c, chamado: str, tipo: str, texto: str, quem: str, quando: str) -> None:
    c.execute("INSERT INTO chamado_eventos (chamado, tipo, texto, quando, quem) VALUES (?,?,?,?,?)",
              (chamado, tipo, texto, quando, quem))


def criar(db: Path, titulo: str, projeto: str, quem: str, agora: datetime, fornecedor: str = "manual") -> dict:
    banco.preparar(db)
    quando = _iso(agora)
    c = banco.conectar(db)
    try:
        with c:
            c.execute("BEGIN IMMEDIATE")
            n = c.execute("SELECT COALESCE(MAX(CAST(SUBSTR(id, 4) AS INTEGER)), 0) FROM chamados").fetchone()[0]
            id = f"CH-{n + 1:03d}"
            c.execute("INSERT INTO chamados (id, fornecedor, titulo, estado, projeto, criado, atualizado, quem)"
                      " VALUES (?,?,?,'aberto',?,?,?,?)", (id, fornecedor, titulo, projeto or "", quando, quando, quem))
            _evento(c, id, "criado", titulo, quem, quando)
    finally:
        c.close()
    return ler(db, id)


def ler(db: Path, id: str) -> dict:
    linhas = _rodar(db, f"SELECT {', '.join(_CHAMADO)} FROM chamados WHERE id = ?", (id,))
    if not linhas:
        raise ChamadoInexistente(id)
    return dict(zip(_CHAMADO, linhas[0]))


def listar(db: Path) -> list[dict]:
    return [dict(zip(_CHAMADO, l)) for l in
            _rodar(db, f"SELECT {', '.join(_CHAMADO)} FROM chamados ORDER BY id")]


def eventos(db: Path, id: str) -> list[dict]:
    return [dict(zip(("tipo", "texto", "quando", "quem"), l)) for l in
            _rodar(db, "SELECT tipo, texto, quando, quem FROM chamado_eventos WHERE chamado = ? ORDER BY id", (id,))]


class Manual:
    nome = "manual"

    def __init__(self, db: Path):
        self.db = db

    def listar(self) -> list[dict]:
        return [c for c in listar(self.db) if c["fornecedor"] == self.nome]

    def ler(self, id: str) -> dict:
        return ler(self.db, id)


def _mudar(db: Path, id: str, estado: str | None, tipo: str, texto: str, quem: str, agora: datetime) -> None:
    quando = _iso(agora)
    c = banco.conectar(db)
    try:
        with c:
            c.execute("BEGIN IMMEDIATE")
            atual = c.execute("SELECT estado FROM chamados WHERE id = ?", (id,)).fetchone()
            if atual is None:
                raise ChamadoInexistente(id)
            if estado is not None:
                if estado not in _SAIDAS[atual[0]]:
                    raise TransicaoInvalida(f"{atual[0]} -> {estado}")
                c.execute("UPDATE chamados SET estado = ? WHERE id = ?", (estado, id))
            c.execute("UPDATE chamados SET atualizado = ? WHERE id = ?", (quando, id))
            _evento(c, id, tipo, texto, quem, quando)
    finally:
        c.close()


def mudar_estado(db: Path, id: str, estado: str, quem: str, agora: datetime) -> dict:
    if estado not in ESTADOS:
        raise ValueError(f"estado desconhecido: {estado}")
    banco.preparar(db)
    _mudar(db, id, estado, "estado", estado, quem, agora)
    return ler(db, id)


def comentar(db: Path, id: str, texto: str, quem: str, agora: datetime) -> None:
    banco.preparar(db)
    _mudar(db, id, None, "comentario", texto, quem, agora)


def registrar_artefato(db: Path, id: str, nome: str, quem: str, agora: datetime) -> None:
    banco.preparar(db)
    _mudar(db, id, None, "artefato", nome, quem, agora)


def ingerir(db: Path, svc: DemandLifecycleService, chamado: str, quem: str, agora: datetime) -> str:
    """Cria a demanda em `intake` com o projeto do chamado; só uma vez por chamado."""
    ch = ler(db, chamado)
    banco.preparar(db)

    def reservar(valor: str, esperado: str) -> bool:
        c = banco.conectar(db)
        try:
            with c:
                return c.execute("UPDATE chamados SET demanda = ? WHERE id = ? AND demanda = ?",
                                 (valor, chamado, esperado)).rowcount == 1
        finally:
            c.close()

    if not reservar("pendente", ""):  # só um pedido passa daqui
        raise JaIngerido(chamado)
    try:
        d = svc.create_demand(ch["titulo"], f"Chamado {chamado} ({ch['fornecedor']})", source=f"chamado:{ch['fornecedor']}")
        if ch["projeto"]:
            svc.update_classification(d.id, {"projeto": ch["projeto"]})
    except BaseException:
        reservar("", "pendente")
        raise
    reservar(d.id, "pendente")
    try:  # meta é enriquecimento: falhar aqui não desfaz a demanda
        metadados.gravar(db, "demanda", d.id, {"origem": {"tipo": "fornecedor", "nome": ch["fornecedor"]}}, agora)
    except Exception:
        pass
    return d.id
