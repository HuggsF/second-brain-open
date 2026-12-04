"""Metadados enriquecidos (origem, modalidade, anexos) num bloco à parte; o motor nunca lê daqui."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from core.nucleo import banco
from core.protocol import registry

ENTIDADES = ("demanda", "nota", "execucao", "chamado", "artefato")


def gravar(db: Path, entidade: str, id: str, meta: dict, agora: datetime) -> None:
    if entidade not in ENTIDADES:
        raise ValueError(f"entidade desconhecida: {entidade}")
    erros = registry.validate("enriquecimento@1", meta)
    if erros:
        raise ValueError("; ".join(erros))
    banco.preparar(db)
    c = banco.conectar(db)
    try:
        with c:
            c.execute("INSERT INTO metadados (entidade, id, dados, atualizado) VALUES (?, ?, ?, ?)"
                      " ON CONFLICT(entidade, id) DO UPDATE SET dados = excluded.dados,"
                      " atualizado = excluded.atualizado",
                      (entidade, str(id), json.dumps(meta, ensure_ascii=False),
                       agora.astimezone(timezone.utc).isoformat()))
    finally:
        c.close()


def ler_varios(db: Path, entidade: str, ids: list[str]) -> dict[str, dict]:
    if not ids or not Path(db).is_file():
        return {}
    c = banco.conectar(db)
    try:
        if not c.execute("SELECT 1 FROM sqlite_master WHERE name='metadados'").fetchone():
            return {}
        marcas = ",".join("?" * len(ids))
        linhas = c.execute(f"SELECT id, dados FROM metadados WHERE entidade = ? AND id IN ({marcas})",
                           (entidade, *map(str, ids))).fetchall()
    finally:
        c.close()
    return {i: json.loads(d) for i, d in linhas}


def ler(db: Path, entidade: str, id: str) -> dict | None:
    return ler_varios(db, entidade, [id]).get(str(id))
