"""Eventos da demanda: o que aconteceu, quando e por quem, sem o conteúdo da demanda.

Ficam no mesmo arquivo do banco de demandas. Cada consumidor (o despachante, por exemplo) guarda até
qual evento já tratou, e só avança depois de tratar.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from core.nucleo import banco

# só ids, tipos e nomes: nada que copie texto da demanda para o registro
DADOS_PERMITIDOS = frozenset({"artefato", "fase_de", "fase_para", "resposta", "tipo_confirmacao",
                              "evento_origem", "bytes", "origem"})


@dataclass
class Evento:
    id: int
    demanda: str
    tipo: str
    quando: str
    quem: str
    dados: dict


def registrar_em(c: sqlite3.Connection, demanda: str, tipo: str, quem: str, dados: dict | None = None,
                 agora: datetime | None = None) -> int:
    """Na transação de quem chama."""
    dados = dict(dados or {})
    fora = set(dados) - DADOS_PERMITIDOS
    if fora:
        raise ValueError(f"evento não guarda {sorted(fora)}")
    quando = (agora or datetime.now(timezone.utc)).isoformat(timespec="seconds")
    cur = c.execute("INSERT INTO eventos (demanda, tipo, quando, quem, dados) VALUES (?, ?, ?, ?, ?)",
                    (demanda, tipo, quando, quem, json.dumps(dados, sort_keys=True)))
    return int(cur.lastrowid)


def confirmar_em(c: sqlite3.Connection, consumidor: str, evento_id: int) -> None:
    c.execute("INSERT INTO posicoes (consumidor, evento_id) VALUES (?, ?) ON CONFLICT(consumidor) "
              "DO UPDATE SET evento_id = MAX(evento_id, excluded.evento_id)", (consumidor, evento_id))


class Eventos:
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

    def registrar(self, demanda: str, tipo: str, quem: str, dados: dict | None = None,
                  agora: datetime | None = None) -> int:
        with self._conectar() as c:
            return registrar_em(c, demanda, tipo, quem, dados, agora)

    def pendentes(self, consumidor: str, limite: int = 100) -> list[Evento]:
        with self._conectar() as c:
            linhas = c.execute(
                "SELECT id, demanda, tipo, quando, quem, dados FROM eventos WHERE id > COALESCE("
                "(SELECT evento_id FROM posicoes WHERE consumidor = ?), 0) ORDER BY id LIMIT ?",
                (consumidor, limite)).fetchall()
        return [Evento(i, d, t, q, w, json.loads(x)) for i, d, t, q, w, x in linhas]

    def confirmar_ate(self, consumidor: str, evento_id: int) -> None:
        with self._conectar() as c:
            confirmar_em(c, consumidor, evento_id)
