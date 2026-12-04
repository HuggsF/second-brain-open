"""Digest diário (08:00 de Brasília): o que andou, o que espera o mantenedor, o lote para aprovar e as medidas.

Só dados do banco, sem modelo. Sai pela outbox com chave por dia, como o briefing: o timer disparar duas vezes não
gera segunda mensagem. O lote são os itens `pronto` do executor de código; cada um é pedido como uma confirmação
(`merge_lote.pedir`, que o despachante manda com botão de link), e o texto cita o número de cada pedido.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from core import evidencias, executor_codigo, merge_lote, orquestrador, politica
from core.briefing import BRASILIA, EFEITO_TEXTO
from core.demand_lifecycle import Phase
from core.nucleo import banco, outbox

MAX_TEXTO = 3500
MAX_LINHA = 200
ATORES = ("politica", orquestrador.ATOR, executor_codigo.ATOR)


@dataclass
class ItemLote:
    demanda: str
    titulo: str
    arquivos: list[tuple[str, int, int]]  # caminho, linhas a mais, linhas a menos
    antes: str
    depois: str
    medido: str
    verde: bool  # o portão de DEV passou com evidência


def _quando(texto: str) -> datetime:
    return datetime.fromisoformat(texto)  # parse: o fuso gravado pode variar entre serviços


def _ler(db_path: Path, sql: str, args: tuple = ()) -> list:
    c = banco.conectar(db_path)
    try:
        return c.execute(sql, args).fetchall()
    finally:
        c.close()


def feito(db_path: Path, agora: datetime) -> list[str]:
    linhas = _ler(db_path, f"SELECT demanda, quando, dados FROM eventos WHERE tipo = 'fase.mudou'"
                           f" AND quem IN ({', '.join('?' * len(ATORES))}) ORDER BY id", ATORES)
    return [f"{d}: {json.loads(x).get('fase_de')} → {json.loads(x).get('fase_para')}"
            for d, q, x in linhas if agora - _quando(q) <= timedelta(hours=24)]


def precisa_de_voce(db_path: Path, svc) -> list[str]:
    linhas = [f"{d}: política recusou: {'; '.join(m)}" for d, m in politica.pendentes_do_mantenedor(db_path)]
    for d in svc.list_demands(Phase.BLOCKED, limit=1000):
        meta = d.blocked_metadata or {}
        if meta.get("blocked_by") in (orquestrador.ATOR, executor_codigo.ATOR):
            linhas.append(f"{d.id}: bloqueada pelo {meta['blocked_by']}: {meta.get('waiting_on') or 'sem motivo'}")
    linhas += [f"{d.id}: espera executor" for d in svc.list_demands(Phase.DEV, limit=1000)]
    linhas += [f"{d.id}: espera juiz" for d in svc.list_demands(Phase.REVIEW, limit=1000)]
    linhas += [f"{d}: {motivo}" for d, motivo in orquestrador.esperando(db_path)]
    for d, estado, resultado in _ler(db_path, "SELECT demanda, estado, resultado FROM lote"
                                              " WHERE estado IN ('falhou', 'conflito', 'deploy_falhou')"
                                              " ORDER BY quando, demanda"):
        ultima = next((l.strip() for l in reversed(resultado.splitlines()) if l.strip()), "sem resultado")
        linhas.append(f"{d}: lote {estado}: {ultima[:120]}")
    return linhas


def linhas_do_lote(itens: list[ItemLote], pedidos: dict[str, int] | None = None) -> list[str]:
    pedidos = pedidos or {}
    linhas = []
    for i in itens:
        mais, menos = sum(a[1] for a in i.arquivos), sum(a[2] for a in i.arquivos)
        pedido = f"; aprovar: pedido {pedidos[i.demanda]}" if i.demanda in pedidos else ""
        linhas.append(f"{i.demanda}: {i.titulo} ({len(i.arquivos)} arquivos, +{mais} -{menos});"
                      f" antes: {i.antes[:60]}; depois: {i.depois[:60]}; medido: {i.medido[:80]}{pedido}")
    if "tudo" in pedidos:
        linhas.append(f"aprovar tudo: pedido {pedidos['tudo']}")
    return linhas


def itens_do_lote(db_path: Path) -> list[ItemLote]:
    """Os itens `pronto` do lote, com o diff resumido e a evidência do último parecer de DEV."""
    itens = []
    for demanda, _ in merge_lote.prontos(db_path):
        dev = [e for e in evidencias.da_demanda(db_path, demanda) if e["fase"] == "dev"]
        dados = dev[-1]["dados"] if dev else {}
        ev = dados.get("evidencia") or {}
        titulo = _ler(db_path, "SELECT title FROM demands WHERE id = ?", (demanda,))
        itens.append(ItemLote(demanda, titulo[0][0] if titulo else "",
                              [tuple(a) for a in dados.get("arquivos") or []], str(ev.get("antes") or "").strip(),
                              str(ev.get("depois") or "").strip(), str(ev.get("metrica") or ""),
                              bool(dev) and dev[-1]["passa"]))
    return itens


def medidas(db_path: Path, agora: datetime) -> list[str]:
    taxa = evidencias.taxa_por_dono(db_path, agora - timedelta(days=30))
    linhas = ["Portão (30 dias): " + (", ".join(f"{d} {p} de {t} no portão ({p / t:.0%})"
                                                for d, (p, t) in sorted(taxa.items())) or "sem pareceres")]
    hoje = agora.astimezone(BRASILIA).date()
    b, lentas = _ler(db_path, "SELECT COALESCE(SUM(bloqueios), 0), COALESCE(SUM(lentas), 0) FROM travas WHERE dia >= ?",
                     ((hoje - timedelta(days=6)).isoformat(),))[0]
    linhas.append(f"Travas do banco (7 dias): {b} bloqueios e {lentas} esperas lentas")
    dia = mes = 0.0
    for real, criada in _ler(db_path, "SELECT COALESCE(real, 0), criada FROM reservas WHERE status IN ('liquidada', 'incerta')"):
        data = _quando(criada).astimezone(BRASILIA).date()
        if (data.year, data.month) == (hoje.year, hoje.month):
            mes += real
            dia += real if data == hoje else 0.0
    linhas.append(f"Gastos: hoje US$ {dia:.4f}, no mês US$ {mes:.4f}")
    abertas = sum(agora - _quando(q) <= timedelta(days=7) for (q,) in _ler(db_path, "SELECT criada FROM descobertas"))
    linhas.append(f"Descoberta: {abertas} demandas abertas em 7 dias")
    return linhas


def _montar(cabeca: str, secoes: list[tuple[str, list[str]]]) -> str:
    """Corta da seção mais longa até caber, com "e mais N" no fim de cada seção cortada."""
    listas = [[l[:MAX_LINHA] for l in ls] for _, ls in secoes]
    cortes = [0] * len(secoes)

    def texto() -> str:
        partes = [cabeca]
        for (titulo, _), ls, n in zip(secoes, listas, cortes):
            partes.append("\n".join([titulo, *(f"- {l}" for l in ls), *([f"e mais {n}"] if n else [])]))
        return "\n\n".join(partes)
    t = texto()
    while len(t) > MAX_TEXTO:
        i = max(range(len(listas)), key=lambda i: len(listas[i]))
        if not listas[i]:
            return t[:MAX_TEXTO]
        listas[i].pop()
        cortes[i] += 1
        t = texto()
    return t


def texto_do_digest(db_path: Path, svc, agora: datetime, lote: list[ItemLote] | None = None,
                    pedidos: dict[str, int] | None = None) -> str:
    lote = lote or []
    secoes = [("Feito (24 h):", feito(db_path, agora) or ["nada andou"]),
              ("Precisa de você:", precisa_de_voce(db_path, svc) or ["nada"]),
              ("Lote:" if lote else "Lote: nada para aprovar", linhas_do_lote(lote, pedidos)),
              ("Medidas:", medidas(db_path, agora))]
    return _montar(f"Digest de {agora.astimezone(BRASILIA):%d/%m}.", secoes)


def enfileirar_digest(db_path: Path, svc, agora: datetime) -> bool:
    """Grava o digest do dia na outbox; False se já saiu hoje. Os pedidos do lote saem antes, numa transação própria:
    se o digest cair no meio, a próxima vez reaproveita os mesmos pedidos."""
    banco.preparar(db_path)
    chave = f"digest:{agora.astimezone(BRASILIA).date().isoformat()}"
    if _ler(db_path, "SELECT 1 FROM outbox WHERE chave = ?", (chave,)):
        return False
    lote = itens_do_lote(db_path)
    pedidos = merge_lote.pedir(db_path, agora) if lote else {}
    texto = texto_do_digest(db_path, svc, agora, lote, pedidos)  # antes da transação: ele abre conexões próprias
    c = banco.conectar(db_path)
    try:
        with c:
            c.execute("BEGIN IMMEDIATE")
            if c.execute("SELECT 1 FROM outbox WHERE chave = ?", (chave,)).fetchone():
                return False
            outbox.enfileirar(c, EFEITO_TEXTO, chave, "no_maximo_uma", {"texto": texto}, agora)
            return True
    finally:
        c.close()
