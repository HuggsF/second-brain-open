"""Briefing diário (até 5 itens) e relatório semanal, montados só dos dados do banco, sem modelo.

O briefing sai pela outbox com um link de avaliação: o mantenedor marca cada item como útil ou não, e a
concordância (itens úteis / itens avaliados) é o portão da Fase 6. O relatório semanal é texto puro. Os dois
usam chave por dia ou semana na outbox: o timer disparar duas vezes não gera segunda mensagem.
"""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from core.confirmacoes import Confirmacoes
from core.nucleo import banco, outbox

BRASILIA = timezone(timedelta(hours=-3))  # sem horário de verão desde 2019
MAX_ITENS = 5
PARADA_DIAS = 7
EFEITO_BRIEFING = "briefing.telegram"
EFEITO_TEXTO = "texto.telegram"
_TABELA = ("CREATE TABLE IF NOT EXISTS briefing_itens (aprovacao_id INTEGER NOT NULL, ordem INTEGER NOT NULL,"
           " chave TEXT NOT NULL, texto TEXT NOT NULL, util INTEGER, PRIMARY KEY (aprovacao_id, ordem))")


@dataclass(frozen=True)
class Item:
    chave: str
    prioridade: int
    texto: str


def _iso(t: datetime) -> str:
    return t.astimezone(timezone.utc).isoformat(timespec="seconds")


def _horas(desde: str, agora: datetime) -> int:
    try:
        t = datetime.fromisoformat(desde)
    except ValueError:
        return 0
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    return max(0, int((agora - t).total_seconds() // 3600))


def preparar(db_path: Path) -> None:
    banco.preparar(db_path)
    c = banco.conectar(db_path)
    try:
        with c:
            c.execute(_TABELA)
    finally:
        c.close()


def itens(db_path: Path, svc, agora: datetime) -> list[Item]:
    """Tudo o que pede atenção, do mais urgente ao menos; o briefing usa os primeiros cinco."""
    achados: list[Item] = []
    c = banco.conectar(db_path)
    try:
        for id, demanda, tipo, criada, descricao in c.execute(
                "SELECT id, demanda, tipo, criada, descricao FROM aprovacoes WHERE respondida_em IS NULL AND expira > ?"
                " AND tipo != 'briefing' ORDER BY criada", (_iso(agora),)):
            quem = demanda or f"PED-{id}"
            o_que = "triagem" if tipo == "triagem" else "uma ação"  # o que a ação faz fica atrás do link
            achados.append(Item(f"aprovacao:{id}", 100 + _horas(criada, agora),
                                f"{quem}: {o_que} espera seu ok há {_horas(criada, agora)}h"))
        for id, demanda, motivo, quando in c.execute(
                "SELECT id, demanda, motivo, atualizada FROM execucoes WHERE estado = 'falhou' AND atualizada > ?",
                (_iso(agora - timedelta(hours=24)),)):
            achados.append(Item(f"execucao-falhou:{id}", 80, f"Execução #{id}{' de ' + demanda if demanda else ''}"
                                                              f" falhou: veja o motivo no painel"))
        for id, efeito, status in c.execute(
                "SELECT id, efeito, status FROM outbox WHERE status IN ('incerto', 'falhou') AND atualizada > ?",
                (_iso(agora - timedelta(hours=48)),)):
            achados.append(Item(f"outbox:{id}", 70, f"Um aviso ({efeito}) ficou {status}: confira se chegou"))
    finally:
        c.close()
    for d in svc.list_demands(limit=200):
        fase = d.phase.value
        if fase == "blocked":
            espera = (d.blocked_metadata or {}).get("waiting_on") or "sem motivo"
            achados.append(Item(f"bloqueada:{d.id}", 60, f"{d.id} · {d.title[:50]} está bloqueada: {str(espera)[:60]}"))
        elif fase not in ("done", "cancelled") and _horas(d.updated_at, agora) // 24 >= PARADA_DIAS:
            dias = _horas(d.updated_at, agora) // 24
            achados.append(Item(f"parada:{d.id}", 40 + min(dias, 19),
                                f"{d.id} · {d.title[:50]} está em {fase} há {dias} dias"))
    return sorted(achados, key=lambda i: (-i.prioridade, i.chave))


def texto_do_briefing(escolhidos: list[Item], agora: datetime) -> str:
    dia = agora.astimezone(BRASILIA).strftime("%d/%m")
    if not escolhidos:
        return f"Bom dia. Briefing de {dia}: nada pedindo você hoje."
    linhas = [f"{n}. {i.texto}" for n, i in enumerate(escolhidos, 1)]
    return f"Bom dia. Briefing de {dia}, {len(escolhidos)} ite{'m' if len(escolhidos) == 1 else 'ns'}:\n" + "\n".join(linhas)


def enfileirar_briefing(db_path: Path, svc, agora: datetime) -> Optional[int]:
    """Grava o briefing do dia (itens, pedido de avaliação e intenção do aviso) numa transação; None se já saiu."""
    preparar(db_path)
    dia = agora.astimezone(BRASILIA).date().isoformat()
    escolhidos = itens(db_path, svc, agora)[:MAX_ITENS]
    texto = texto_do_briefing(escolhidos, agora)
    c = banco.conectar(db_path)
    try:
        with c:
            c.execute("BEGIN IMMEDIATE")
            if c.execute("SELECT 1 FROM outbox WHERE chave = ?", (f"briefing:{dia}",)).fetchone():
                return None
            aid = Confirmacoes.pedir_em(c, "", "briefing", None, dia, agora, efeito=EFEITO_BRIEFING)
            c.execute("UPDATE aprovacoes SET descricao = ? WHERE id = ?", (f"Briefing de {dia}", aid))
            for ordem, item in enumerate(escolhidos):
                c.execute("INSERT INTO briefing_itens (aprovacao_id, ordem, chave, texto) VALUES (?, ?, ?, ?)",
                          (aid, ordem, item.chave, item.texto))
            outbox.enfileirar(c, EFEITO_BRIEFING, f"briefing:{dia}", "no_maximo_uma",
                              {"aprovacao_id": aid, "texto": texto, "itens": len(escolhidos)}, agora)
            return aid
    finally:
        c.close()


def itens_avaliaveis(db_path: Path, aprovacao_id: int) -> list[dict]:
    preparar(db_path)
    c = banco.conectar(db_path)
    try:
        return [{"ordem": o, "texto": t, "util": None if u is None else bool(u)} for o, t, u in c.execute(
            "SELECT ordem, texto, util FROM briefing_itens WHERE aprovacao_id = ? ORDER BY ordem", (aprovacao_id,))]
    finally:
        c.close()


def avaliar(db_path: Path, codigo: str, notas: dict, agora: datetime) -> int:
    """Grava útil/não útil de cada item e fecha o link, numa transação; devolve quantos itens foram avaliados."""
    c = banco.conectar(db_path)
    try:
        with c:
            c.execute("BEGIN IMMEDIATE")
            conf = Confirmacoes.responder_em(c, codigo, "aprovada", "", agora)
            if conf.tipo != "briefing":
                raise ValueError("este link não é de briefing")
            ordens = {r[0] for r in c.execute("SELECT ordem FROM briefing_itens WHERE aprovacao_id = ?", (conf.id,))}
            vistas = set()
            for chave, util in notas.items():
                try:
                    ordem = int(chave)
                except (TypeError, ValueError):
                    raise ValueError(f"item {chave!r} não existe") from None
                if ordem not in ordens or ordem in vistas or not isinstance(util, bool):
                    raise ValueError(f"item {chave!r} não existe ou a nota não é sim/não")
                c.execute("UPDATE briefing_itens SET util = ? WHERE aprovacao_id = ? AND ordem = ?",
                          (int(util), conf.id, ordem))
                vistas.add(ordem)
            if vistas != ordens:
                raise ValueError("avalie todos os itens")
            return len(vistas)
    finally:
        c.close()


def concordancia(db_path: Path, agora: datetime, dias: int = 30) -> tuple[int, int, int]:
    """(itens úteis, itens avaliados, itens enviados) dos briefings dos últimos *dias*."""
    preparar(db_path)
    c = banco.conectar(db_path)
    try:
        uteis, total, enviados = c.execute(
            "SELECT COALESCE(SUM(i.util), 0), COUNT(i.util), COUNT(*) FROM briefing_itens i JOIN aprovacoes a ON a.id = i.aprovacao_id"
            " WHERE a.criada > ?", (_iso(agora - timedelta(days=dias)),)).fetchone()
        return int(uteis), int(total), int(enviados)
    finally:
        c.close()


def texto_do_relatorio(db_path: Path, agora: datetime) -> str:
    inicio = agora - timedelta(days=7)
    c = banco.conectar(db_path)
    try:
        fases = c.execute("SELECT demanda, dados FROM eventos WHERE tipo = 'fase.mudou' AND quando > ? ORDER BY id",
                          (_iso(inicio),)).fetchall()
        estados = dict(c.execute("SELECT para, COUNT(*) FROM transicoes WHERE quando > ? AND para IN"
                                 " ('concluida', 'falhou', 'recusada', 'expirada') GROUP BY para", (_iso(inicio),)))
        gasto = c.execute("SELECT COALESCE(SUM(real), 0) FROM reservas WHERE status IN ('liquidada', 'incerta')"
                          " AND criada > ?", (_iso(inicio),)).fetchone()[0]
        respostas = c.execute("SELECT criada, respondida_em FROM aprovacoes WHERE respondida_em > ? AND tipo != 'briefing'",
                              (_iso(inicio),)).fetchall()
    finally:
        c.close()
    uteis, avaliados, _ = concordancia(db_path, agora, dias=7)
    horas = sorted(_horas(criada, datetime.fromisoformat(resp)) for criada, resp in respostas)
    mediana = f"{horas[len(horas) // 2]}h" if horas else "sem respostas"
    movidas = [f"{d} ({json.loads(x).get('fase_de')} → {json.loads(x).get('fase_para')})" for d, x in fases]
    semana = f"{inicio.astimezone(BRASILIA):%d/%m} a {agora.astimezone(BRASILIA):%d/%m}"
    return "\n".join([
        f"Relatório da semana, {semana}.",
        f"Demandas que mudaram de fase: {len(movidas)}{': ' + '; '.join(movidas[:8]) if movidas else ''}.",
        "Execuções: " + ", ".join(f"{estados.get(e, 0)} {n}" for e, n in (
            ("concluida", "concluídas"), ("falhou", "falharam"), ("recusada", "recusadas"), ("expirada", "expiraram"))) + ".",
        f"Gasto do agente: US$ {gasto:.4f}.",
        f"Pedidos de ok respondidos: {len(respostas)} (mediana {mediana}).",
        f"Briefing: {uteis} de {avaliados} itens avaliados como úteis"
        + (f" ({uteis / avaliados:.0%})." if avaliados else "."),
    ])


def enfileirar_relatorio(db_path: Path, agora: datetime) -> bool:
    preparar(db_path)
    hoje = agora.astimezone(BRASILIA).date()
    domingo = hoje - timedelta(days=(hoje.weekday() + 1) % 7)  # disparo atrasado para segunda ainda é desta semana
    texto = texto_do_relatorio(db_path, agora)  # antes da transação: ele abre conexões próprias
    c = banco.conectar(db_path)
    try:
        with c:
            c.execute("BEGIN IMMEDIATE")
            chave = f"relatorio:{domingo.isoformat()}"
            if c.execute("SELECT 1 FROM outbox WHERE chave = ?", (chave,)).fetchone():
                return False
            outbox.enfileirar(c, EFEITO_TEXTO, chave, "no_maximo_uma", {"texto": texto},
                              agora)
            return True
    finally:
        c.close()
