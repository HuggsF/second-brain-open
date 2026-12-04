"""Evidências dos portões: o parecer, os motivos e o que o dono entregou (artefato, comandos, saídas, métrica).

Todo parecer grava aqui, passe ou não; a taxa no portão por dono (regra de entrada do próximo dono) sai daqui.
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from core.nucleo import banco
from core.portoes import Parecer

MAX_DADOS = 20_000


def _dados(dados: dict) -> str:
    texto = json.dumps(dados, ensure_ascii=False, sort_keys=True, default=str)
    if len(texto) <= MAX_DADOS:
        return texto
    # cortado continua JSON: o início do original vai como texto
    return json.dumps({"cortado": True, "inicio": texto[:MAX_DADOS - 200]}, ensure_ascii=False)


def gravar(db_path: Path, demanda: str, fase: str, dono: str, parecer: Parecer, dados: dict, agora: datetime) -> int:
    c = banco.conectar(db_path)
    try:
        with c:
            cur = c.execute("INSERT INTO evidencias (demanda, fase, quando, dono, passa, motivos, dados)"
                            " VALUES (?, ?, ?, ?, ?, ?, ?)",
                            (demanda, fase, agora.isoformat(timespec="seconds"), dono, int(parecer.passa),
                             json.dumps(parecer.motivos, ensure_ascii=False), _dados(dados)))
            return int(cur.lastrowid)
    finally:
        c.close()


def da_demanda(db_path: Path, id: str) -> list[dict]:
    c = banco.conectar(db_path)
    try:
        linhas = c.execute("SELECT fase, quando, dono, passa, motivos, dados FROM evidencias WHERE demanda = ?"
                           " ORDER BY id", (id,)).fetchall()
    finally:
        c.close()
    return [{"fase": f, "quando": q, "dono": d, "passa": bool(p), "motivos": json.loads(m), "dados": json.loads(x)}
            for f, q, d, p, m, x in linhas]


def taxa_por_dono(db_path: Path, desde: datetime) -> dict[str, tuple[int, int]]:
    """{dono: (passaram, total)} dos pareceres desde *desde*."""
    c = banco.conectar(db_path)
    try:
        linhas = c.execute("SELECT dono, passa, quando FROM evidencias").fetchall()
    finally:
        c.close()
    taxa: dict[str, tuple[int, int]] = {}
    for dono, passa, quando in linhas:
        if datetime.fromisoformat(quando) >= desde:  # parse: o fuso gravado pode variar entre serviços
            p, t = taxa.get(dono, (0, 0))
            taxa[dono] = (p + int(passa), t + 1)
    return taxa


def pronto_para_proximo(passaram: int, total: int) -> bool:
    """Regra de entrada do próximo dono: pelo menos 5 fases julgadas e pelo menos 80% passando no portão."""
    return total >= 5 and passaram >= 0.8 * total
