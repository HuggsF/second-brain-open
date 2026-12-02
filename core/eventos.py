"""Eventos da demanda: o que aconteceu, quando e por quem, sem o conteúdo da demanda.

Ficam no mesmo arquivo do banco de demandas. Cada consumidor (o despachante, por exemplo) guarda até
qual evento já tratou, e só avança depois de tratar.
"""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

# só ids, tipos e nomes: nada que copie texto da demanda para o registro
DADOS_PERMITIDOS = frozenset({"artefato", "fase_de", "fase_para", "resposta", "tipo_confirmacao",
                              "evento_origem", "bytes"})


@dataclass
class Evento:
    id: int
    demanda: str
    tipo: str
    quando: str
    quem: str
    dados: dict


class Eventos:
    def __init__(self, db_path: Path) -> None:
        self._db = Path(db_path)
        self._db.parent.mkdir(parents=True, exist_ok=True)
        with self._conectar() as c:
            c.execute("CREATE TABLE IF NOT EXISTS eventos (id INTEGER PRIMARY KEY AUTOINCREMENT, demanda TEXT NOT NULL,"
                      " tipo TEXT NOT NULL, quando TEXT NOT NULL, quem TEXT NOT NULL, dados TEXT NOT NULL DEFAULT '{}')")
            c.execute("CREATE TABLE IF NOT EXISTS posicoes (consumidor TEXT PRIMARY KEY, evento_id INTEGER NOT NULL)")

    def _conectar(self) -> sqlite3.Connection:
        c = sqlite3.connect(str(self._db))
        c.execute("PRAGMA journal_mode=WAL")
        return c

    def registrar(self, demanda: str, tipo: str, quem: str, dados: dict | None = None,
                  agora: datetime | None = None) -> int:
        dados = dict(dados or {})
        fora = set(dados) - DADOS_PERMITIDOS
        if fora:
            raise ValueError(f"evento não guarda {sorted(fora)}")
        quando = (agora or datetime.now(timezone.utc)).isoformat(timespec="seconds")
        with self._conectar() as c:
            cur = c.execute("INSERT INTO eventos (demanda, tipo, quando, quem, dados) VALUES (?, ?, ?, ?, ?)",
                            (demanda, tipo, quando, quem, json.dumps(dados, sort_keys=True)))
            return int(cur.lastrowid)

    def pendentes(self, consumidor: str, limite: int = 100) -> list[Evento]:
        with self._conectar() as c:
            linhas = c.execute(
                "SELECT id, demanda, tipo, quando, quem, dados FROM eventos WHERE id > COALESCE("
                "(SELECT evento_id FROM posicoes WHERE consumidor = ?), 0) ORDER BY id LIMIT ?",
                (consumidor, limite)).fetchall()
        return [Evento(i, d, t, q, w, json.loads(x)) for i, d, t, q, w, x in linhas]

    def confirmar_ate(self, consumidor: str, evento_id: int) -> None:
        with self._conectar() as c:
            c.execute("INSERT INTO posicoes (consumidor, evento_id) VALUES (?, ?) ON CONFLICT(consumidor) "
                      "DO UPDATE SET evento_id = MAX(evento_id, excluded.evento_id)", (consumidor, evento_id))
