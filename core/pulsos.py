"""Sentidos: cada serviço bate um pulso a cada volta, e o vigia avisa quem parou de bater.

Também conta as travas do banco por dia: `database is locked` que passou do timeout (bloqueio) e espera acima de 1 s
para começar uma transação (lenta). Os números dizem quando o SQLite deixou de bastar.
"""
from __future__ import annotations

import logging
import sqlite3
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable

from core.briefing import BRASILIA
from core.nucleo import banco

# intervalo máximo entre pulsos; uma volta lenta legítima não pode passar disso
ESPERADOS: dict[str, timedelta] = {
    "ponte": timedelta(minutes=5),  # long polling de 25 s, e o relay espera até 60 s por chamada
    "despachante": timedelta(minutes=3),
    "agente": timedelta(minutes=20),  # uma execução roda várias chamadas ao modelo antes da próxima volta
    "coletor": timedelta(minutes=75),  # timer de hora em hora
    "descoberta": timedelta(minutes=75),  # timer de hora em hora
    "orquestrador": timedelta(minutes=25),  # timer de 10 min
}
LENTA_S = 1.0
_log = logging.getLogger(__name__)


def _iso(t: datetime) -> str:
    return t.isoformat(timespec="seconds")


def hora(iso: str) -> str:
    return datetime.fromisoformat(iso).astimezone(BRASILIA).strftime("%H:%M")


def _gravar(db_path: Path, sql: str, args: tuple) -> None:
    """Escrita que nunca levanta: o sentido não pode derrubar o serviço que observa."""
    try:
        c = banco.conectar(db_path)
        try:
            with c:
                c.execute(sql, args)
        finally:
            c.close()
    except Exception as exc:
        _log.warning("pulsos: não gravou (%s: %s)", type(exc).__name__, exc)


def bater(db_path: Path, servico: str, agora: datetime) -> None:
    _gravar(db_path, "INSERT INTO pulsos (servico, em) VALUES (?, ?) ON CONFLICT(servico) DO UPDATE SET em = excluded.em",
            (servico, _iso(agora)))


def registrar_trava(db_path: Path, servico: str, agora: datetime, lenta: bool) -> None:
    coluna = "lentas" if lenta else "bloqueios"
    _gravar(db_path, f"INSERT INTO travas (dia, servico, {coluna}) VALUES (?, ?, 1) ON CONFLICT(dia, servico)"
                     f" DO UPDATE SET {coluna} = {coluna} + 1",
            (agora.astimezone(BRASILIA).date().isoformat(), servico))


def bloqueio(exc: BaseException) -> bool:
    """`database is locked` que passou do timeout da conexão."""
    return isinstance(exc, sqlite3.OperationalError) and "locked" in str(exc)


def comecar(c: sqlite3.Connection) -> float:
    """`BEGIN IMMEDIATE` cronometrado: devolve os segundos esperando a trava."""
    inicio = time.monotonic()
    c.execute("BEGIN IMMEDIATE")
    return time.monotonic() - inicio


def anotar_espera(db_path: Path, servico: str, agora: datetime, segundos: float) -> None:
    """Chame depois de a transação fechar: gravar dentro dela esperaria pela própria trava."""
    if segundos > LENTA_S:
        registrar_trava(db_path, servico, agora, lenta=True)


def atrasados_em(c: sqlite3.Connection, agora: datetime, esperados: dict[str, timedelta] = ESPERADOS) -> dict[str, str]:
    """{servico: último pulso} dos atrasados; quem nunca bateu pode não estar instalado aqui e não conta."""
    return {s: em for s, em in c.execute("SELECT servico, em FROM pulsos")
            if s in esperados and agora - datetime.fromisoformat(em) > esperados[s]}


def resumo_travas_em(c: sqlite3.Connection, agora: datetime) -> tuple[int, int]:
    b, l = c.execute("SELECT COALESCE(SUM(bloqueios), 0), COALESCE(SUM(lentas), 0) FROM travas WHERE dia = ?",
                     (agora.astimezone(BRASILIA).date().isoformat(),)).fetchone()
    return int(b), int(l)


def _ler(db_path: Path, f, *args):
    c = banco.conectar(db_path)
    try:
        return f(c, *args)
    finally:
        c.close()


def ultimos(db_path: Path) -> dict[str, str]:
    """{servico: último pulso} de todos que já bateram."""
    return dict(_ler(db_path, lambda c: c.execute("SELECT servico, em FROM pulsos").fetchall()))


def atrasados(db_path: Path, agora: datetime, esperados: dict[str, timedelta] = ESPERADOS) -> dict[str, str]:
    return _ler(db_path, atrasados_em, agora, esperados)


def resumo_travas(db_path: Path, agora: datetime) -> tuple[int, int]:
    return _ler(db_path, resumo_travas_em, agora)


def linha_de_estado(c: sqlite3.Connection, agora: datetime) -> str:
    """O que há a dizer no /estado; vazio quando tudo está bem."""
    partes = []
    atr = atrasados_em(c, agora)
    if atr:
        partes.append("Sem sinal: " + ", ".join(f"{s} ({hora(em)})" for s, em in sorted(atr.items())) + ".")
    b, l = resumo_travas_em(c, agora)
    if b or l:
        partes.append(f"Travas do banco hoje: {b} bloqueios, {l} esperas lentas.")
    return "\n".join(partes)


def vigiar(db_path: Path, agora: datetime, enviar: Callable[[str], None],
           esperados: dict[str, timedelta] = ESPERADOS) -> list[str]:
    """Avisa cada transição (atrasou, voltou) e grava o estado só depois do envio: falhou, a próxima volta tenta."""
    atr = atrasados(db_path, agora, esperados)
    gravado = dict(_ler(db_path, lambda c: c.execute("SELECT servico, atrasado FROM vigia").fetchall()))
    enviadas = []
    for servico in esperados:
        atrasado = servico in atr
        if atrasado == bool(gravado.get(servico)):
            continue
        texto = (f"⚠️ {servico} sem sinal desde {hora(atr[servico])}. Confira: systemctl status huggsos-{servico}"
                 if atrasado else f"✅ {servico} voltou.")
        enviar(texto)
        enviadas.append(texto)
        c = banco.conectar(db_path)
        try:
            with c:
                c.execute("INSERT INTO vigia (servico, atrasado, desde) VALUES (?, ?, ?) ON CONFLICT(servico)"
                          " DO UPDATE SET atrasado = excluded.atrasado, desde = excluded.desde",
                          (servico, int(atrasado), _iso(agora)))
        finally:
            c.close()
    return enviadas
