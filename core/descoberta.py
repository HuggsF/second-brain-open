"""Descoberta (camada 2): sinais que o sistema já mede viram demandas em intake, com evidência e critério de sucesso.

Não decide nada: a triagem fica vazia e a política só avalia demanda triada, então nada que abre aqui anda sozinho.
A recorrência de notas fica fora: `core/recorrencia.py` já a propõe ao inbox, e duas fontes dariam duas propostas.
"""
from __future__ import annotations

import logging
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from core import pausa
from core.briefing import BRASILIA
from core.demand_lifecycle import Demand, DemandLifecycleService, Phase
from core.eventos import registrar_em
from core.nucleo import banco
from core.nucleo.execucoes import Estado

ATOR = "descoberta"
JANELA = timedelta(days=7)
MIN_FALHAS = 3
DIAS_PARADA = 7
MAX_BLOQUEIOS_DIA = 5
MAX_POR_DIA = 3
REPETIR_APOS = timedelta(days=30)
_PARADAS = (Phase.SPIKE, Phase.SPEC, Phase.DEV, Phase.REVIEW, Phase.BLOCKED)
_FECHADAS = (Phase.DONE.value, Phase.CANCELLED.value)
_log = logging.getLogger(__name__)


@dataclass
class Sinal:
    origem: str
    assunto: str
    titulo: str
    descricao: str
    evidencia: str
    criterio_sucesso: dict


def _ler(db_path: Path, sql: str, args: tuple = ()) -> list:
    c = banco.conectar(db_path)
    try:
        return c.execute(sql, args).fetchall()
    finally:
        c.close()


def _falhas(db_path: Path, agora: datetime, origem: str, tabela: str, coluna: str, chave: str, estado: str,
            nome: str) -> list[Sinal]:
    consulta = f"SELECT {chave}, atualizada FROM {tabela} WHERE {coluna} = '{estado}'"
    # parse em Python: o fuso gravado pode variar entre serviços, e a comparação de texto erraria
    grupos = Counter(k for k, quando in _ler(db_path, consulta) if agora - datetime.fromisoformat(quando) <= JANELA)
    return [Sinal(origem, k, f"{n} falhas de {nome} {k} em 7 dias",
                  f"{nome.capitalize()} {k} falhou {n} vezes nos últimos 7 dias.",
                  f"{consulta}, atualizada nos últimos 7 dias: {n} linhas",
                  {"metrica": f"falhas de {k} em 7 dias", "linha_base": str(n), "alvo": "0"})
            for k, n in sorted(grupos.items()) if n >= MIN_FALHAS]


def falhas_de_entrega(db_path: Path, agora: datetime) -> list[Sinal]:
    return _falhas(db_path, agora, "entrega", "outbox", "status", "efeito", "falhou", "entrega")


def falhas_de_passos(db_path: Path, agora: datetime) -> list[Sinal]:
    return _falhas(db_path, agora, "passos", "execucoes", "estado", "tipo", Estado.FALHOU.value, "passo")


def demandas_paradas(db_path: Path, agora: datetime) -> list[Sinal]:
    # mede contra `agora`, não o relógio, para a fonte ser pura (Demand.days_in_current_phase usa o relógio)
    linhas = _ler(db_path, f"SELECT id, phase, updated_at FROM demands WHERE phase IN ({', '.join('?' * len(_PARADAS))})"
                           " ORDER BY id", tuple(p.value for p in _PARADAS))
    sinais = []
    for dem, fase, quando in linhas:
        dias = (agora - datetime.fromisoformat(quando)).days
        if dias > DIAS_PARADA:
            sinais.append(Sinal("parada", dem, f"{dem} parada em {fase} há {dias} dias",
                                f"A demanda {dem} está em {fase} há {dias} dias sem mudar de fase.",
                                f"demands.phase = {fase}, updated_at = {quando}",
                                {"metrica": f"dias de {dem} em {fase}", "linha_base": str(dias), "alvo": "0"}))
    return sinais


def gatilho_banco(db_path: Path, agora: datetime) -> list[Sinal]:
    desde = (agora.astimezone(BRASILIA).date() - timedelta(days=6)).isoformat()
    consulta = "SELECT dia, SUM(bloqueios) FROM travas WHERE dia >= ? GROUP BY dia"
    dias = {d: n for d, n in _ler(db_path, consulta, (desde,)) if n > MAX_BLOQUEIOS_DIA}
    if not dias:
        return []
    pior = max(dias, key=dias.get)
    return [Sinal("banco", "postgresql", "Trocar o banco de SQLite para PostgreSQL",
                  "O SQLite passou do gatilho do desenho: mais de 5 bloqueios num dia. É T3 (banco e arquitetura):"
                  " vai ao mantenedor, não à política, e a troca precisa de uma ADR.",
                  f"{consulta} (dia >= {desde}): " + ", ".join(f"{d} = {n}" for d, n in sorted(dias.items())),
                  {"metrica": "bloqueios do banco por dia", "linha_base": str(dias[pior]), "alvo": "0"})]


def fontes():
    """Na ordem de prioridade: com o máximo do dia, as primeiras passam antes."""
    return gatilho_banco, falhas_de_entrega, falhas_de_passos, demandas_paradas


def sinais(db_path: Path, agora: datetime) -> list[Sinal]:
    todos = []
    for fonte in fontes():
        try:
            todos += fonte(db_path, agora)
        except Exception:
            _log.exception("descoberta: a fonte %s falhou", getattr(fonte, "__name__", fonte))
    return todos


def _bloqueada(svc: DemandLifecycleService, linha, agora: datetime) -> bool:
    if linha is None:
        return False
    demanda: Demand | None = svc.get_demand(linha[0])
    if demanda is None:
        return False
    # aberta, ou recusada ou resolvida há pouco (o sinal pode ser resíduo)
    return demanda.phase.value not in _FECHADAS or agora - datetime.fromisoformat(linha[1]) < REPETIR_APOS


def rodar(svc: DemandLifecycleService, db_path: Path, agora: datetime) -> list[str]:
    """Abre uma demanda por sinal novo, até MAX_POR_DIA no dia de Brasília; devolve os ids abertos."""
    if pausa.pausado(db_path):
        return []
    hoje = agora.astimezone(BRASILIA).date()
    abertas_hoje = sum(datetime.fromisoformat(q).astimezone(BRASILIA).date() == hoje
                       for (q,) in _ler(db_path, "SELECT criada FROM descobertas"))
    abertas = []
    for s in sinais(db_path, agora):
        if abertas_hoje >= MAX_POR_DIA:
            break
        linha = next(iter(_ler(db_path, "SELECT demanda, criada FROM descobertas WHERE origem = ? AND assunto = ?",
                               (s.origem, s.assunto))), None)
        if _bloqueada(svc, linha, agora):
            continue
        dem = svc.create_demand(s.titulo, s.descricao, source=ATOR).id
        svc.update_artefact(dem, "criterio_sucesso", s.criterio_sucesso)
        svc.update_artefact(dem, "evidencia", s.evidencia)
        c = banco.conectar(db_path)
        try:
            with c:
                c.execute("INSERT INTO descobertas (origem, assunto, demanda, criada) VALUES (?, ?, ?, ?)"
                          " ON CONFLICT(origem, assunto) DO UPDATE SET demanda = excluded.demanda,"
                          " criada = excluded.criada", (s.origem, s.assunto, dem, agora.isoformat(timespec="seconds")))
                registrar_em(c, dem, "descoberta.abriu", ATOR, {"origem": s.origem}, agora=agora)
        finally:
            c.close()
        abertas.append(dem)
        abertas_hoje += 1
    return abertas
