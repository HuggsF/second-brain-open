"""Reserva de orçamento: a estimativa fica presa antes da chamada paga; o custo real liquida e a sobra volta."""
from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Optional

from core.nucleo import banco


class OrcamentoInsuficiente(Exception):
    pass


def _iso(t: datetime) -> str:
    return t.isoformat(timespec="seconds")


def reservado(c: sqlite3.Connection) -> float:
    return float(c.execute("SELECT COALESCE(SUM(estimado), 0) FROM reservas WHERE status = 'reservada'").fetchone()[0])


def reservar(c: sqlite3.Connection, chave: str, estimado: float, disponivel: float, agora: datetime,
             execucao_id: Optional[int] = None) -> None:
    """Dentro da transação de quem chama. *disponivel* é o que o orçamento ainda permite (sem as reservas)."""
    if estimado < 0:
        raise ValueError("estimativa negativa")
    if c.execute("SELECT 1 FROM reservas WHERE chave = ?", (chave,)).fetchone():
        raise ValueError(f"reserva {chave} já existe")
    if reservado(c) + estimado > disponivel + 1e-9:
        raise OrcamentoInsuficiente(f"reserva de {estimado:.4f} passa do disponível {disponivel:.4f}")
    c.execute("INSERT INTO reservas (execucao_id, chave, estimado, criada, atualizada) VALUES (?, ?, ?, ?, ?)",
              (execucao_id, chave, estimado, _iso(agora), _iso(agora)))


def status(c: sqlite3.Connection, chave: str) -> Optional[str]:
    linha = c.execute("SELECT status FROM reservas WHERE chave = ?", (chave,)).fetchone()
    return linha[0] if linha else None


def liquidar(c: sqlite3.Connection, chave: str, real: float, agora: datetime) -> float:
    """Fecha a reserva pelo custo real; devolve a sobra (estimado - real, nunca negativa)."""
    linha = c.execute("SELECT estimado FROM reservas WHERE chave = ? AND status = 'reservada'", (chave,)).fetchone()
    if linha is None:
        raise KeyError(f"reserva aberta {chave}")
    c.execute("UPDATE reservas SET status = 'liquidada', real = ?, atualizada = ? WHERE chave = ?",
              (real, _iso(agora), chave))
    return max(0.0, float(linha[0]) - real)


def devolver(c: sqlite3.Connection, chave: str, agora: datetime) -> None:
    c.execute("UPDATE reservas SET status = 'devolvida', real = 0, atualizada = ? WHERE chave = ?"
              " AND status = 'reservada'", (_iso(agora), chave))


class Reservas:
    def __init__(self, db_path: Path) -> None:
        self._db = Path(db_path)
        banco.preparar(self._db)

    def status(self, chave: str) -> Optional[str]:
        c = banco.conectar(self._db)
        try:
            return status(c, chave)
        finally:
            c.close()
