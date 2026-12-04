"""Política de autonomia (ADR-008): aprova sozinha a triagem de baixo risco, grava o motivo e manda o resto ao mantenedor.

Código determinístico, não um agente. `avaliar` é pura; `aplicar` lê o banco, grava a decisão e move a demanda.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from core import pausa
from core.demand_lifecycle import DemandLifecycleService, MissingArtefactError, Phase
from core.eventos import registrar_em
from core.nucleo import banco
from core.triagem import Trilha, aprovar_triagem, erros_triagem

ATOR = "politica"
LIMITE_EM_ANDAMENTO = 2
_TRILHAS = (Trilha.CORRECAO_DIRETA.value, Trilha.LEVE.value)
_EM_ANDAMENTO = (Phase.SPIKE, Phase.SPEC, Phase.DEV, Phase.REVIEW)
APROVADA = "todos os critérios da política valeram"


@dataclass
class Decisao:
    aprova: bool
    motivos: list[str]


def _criterio_medivel(valor) -> bool:
    return isinstance(valor, dict) and all(str(valor.get(k) or "").strip() for k in ("metrica", "linha_base", "alvo"))


def avaliar(demanda, *, em_andamento: int, disponivel_usd: float, estimativa_usd: float, pausado: bool) -> Decisao:
    """Aprova só quando todos os critérios valem; cada um que falha vira um motivo."""
    artefatos = demanda.artefacts or {}
    triagem = artefatos.get("triagem") if isinstance(artefatos.get("triagem"), dict) else {}
    motivos: list[str] = []
    if triagem.get("trilha") not in _TRILHAS:
        motivos.append(f"trilha {triagem.get('trilha') or 'vazia'} fora da política (só correcao_direta ou leve)")
    # o leve sem criterios_de_aceite também cai aqui: erros_triagem já o recusa
    motivos += [f"triagem: {e}" for e in erros_triagem({**triagem, "aprovada_por": ATOR})]
    if not _criterio_medivel(artefatos.get("criterio_sucesso")):
        motivos.append("sem critério de sucesso medível (metrica, linha_base e alvo)")
    if triagem.get("toca_producao"):
        motivos.append("toca banco ou servidor de produção")
    # T3 e mudança grande vão sempre ao mantenedor, mesmo com rebaixamento registrado
    if triagem.get("t3"):
        motivos.append("T3 = sim (integração ou automação)")
    if triagem.get("t4") is False:
        motivos.append("T4 = não (mudança grande)")
    if disponivel_usd <= 0 or estimativa_usd > disponivel_usd:
        motivos.append(f"estimativa US$ {estimativa_usd:.2f} acima do disponível US$ {max(disponivel_usd, 0):.2f}")
    if em_andamento >= LIMITE_EM_ANDAMENTO:
        motivos.append(f"{em_andamento} demandas em andamento (limite {LIMITE_EM_ANDAMENTO})")
    if pausado:
        motivos.append("sistema pausado")
    return Decisao(False, motivos) if motivos else Decisao(True, [APROVADA])


def em_andamento(svc: DemandLifecycleService) -> int:
    c = banco.conectar(svc.db_path)
    try:
        return c.execute(f"SELECT COUNT(*) FROM demands WHERE phase IN ({', '.join('?' * len(_EM_ANDAMENTO))})",
                         [p.value for p in _EM_ANDAMENTO]).fetchone()[0]
    finally:
        c.close()


def _ultima(c, demanda_id: str):
    linha = c.execute("SELECT aprova, motivos FROM decisoes_politica WHERE demanda = ? ORDER BY id DESC LIMIT 1",
                      (demanda_id,)).fetchone()
    return (bool(linha[0]), json.loads(linha[1])) if linha else None


def aplicar(svc: DemandLifecycleService, db_path: Path, demanda_id: str, agora: datetime, *,
            disponivel_usd: float, estimativa_usd: float) -> Decisao:
    """Avalia a demanda em intake com triagem; se aprova, aprova a triagem e move para SPIKE. Grava só o que muda."""
    demanda = svc.get_demand(demanda_id)
    if demanda is None:
        raise ValueError(f"demanda {demanda_id} não encontrada")
    atual = (demanda.artefacts or {}).get("triagem")
    if demanda.phase != Phase.INTAKE or not isinstance(atual, dict) or not atual:
        raise ValueError(f"{demanda_id}: a política só decide demanda em intake com triagem")
    decisao = avaliar(demanda, em_andamento=em_andamento(svc), disponivel_usd=disponivel_usd,
                      estimativa_usd=estimativa_usd, pausado=pausa.pausado(db_path))
    if decisao.aprova:
        aprovada, _ = aprovar_triagem(atual, atual["trilha"], ATOR, agora, None)
        svc.update_artefact(demanda_id, "triagem", aprovada)
        try:
            svc.transition(demanda_id, Phase.SPIKE, actor=ATOR, reason="política de autonomia")
        except MissingArtefactError as exc:  # o catálogo de produtos do perfil, por exemplo: desfaz e recusa
            svc.update_artefact(demanda_id, "triagem", atual)
            decisao = Decisao(False, [f"portão intake->spike recusou: {exc.detail or ', '.join(exc.missing)}"])
    c = banco.conectar(db_path)
    try:
        with c:
            c.execute("BEGIN IMMEDIATE")
            if _ultima(c, demanda_id) != (decisao.aprova, decisao.motivos):
                c.execute("INSERT INTO decisoes_politica (demanda, quando, aprova, motivos) VALUES (?, ?, ?, ?)",
                          (demanda_id, agora.isoformat(timespec="seconds"), int(decisao.aprova),
                           json.dumps(decisao.motivos, ensure_ascii=False)))
                registrar_em(c, demanda_id, "politica.decidiu", ATOR,
                             {"resposta": "aprovada" if decisao.aprova else "recusada"}, agora=agora)
    finally:
        c.close()
    return decisao


def pendentes_do_mantenedor(db_path: Path) -> list[tuple[str, list[str]]]:
    """Demandas ainda em intake cuja última decisão da política recusou, com os motivos (o digest lê daqui)."""
    c = banco.conectar(db_path)
    try:
        linhas = c.execute(
            "SELECT p.demanda, p.motivos FROM decisoes_politica p JOIN demands d ON d.id = p.demanda"
            " WHERE p.id = (SELECT MAX(id) FROM decisoes_politica WHERE demanda = p.demanda)"
            " AND p.aprova = 0 AND d.phase = 'intake' ORDER BY p.id").fetchall()
    finally:
        c.close()
    return [(d, json.loads(m)) for d, m in linhas]
