"""Ligação do agente ReAct com o resto: ferramentas padrão, orçamento do dia e o executor que toma execuções."""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

from core import pausa
from core.agente.react import ESQUEMA, ESQUEMA_LOCAL, Agente, Ferramenta
from core.cost import CostRecord
from core.nucleo import banco, motor
from core.nucleo.execucoes import Execucao, Execucoes
from core.policy.classes import ToolClass

TIPO = "react"
logger = logging.getLogger(__name__)
EFEITO_MENSAGEM = "mensagem.telegram"


def esquema_do_perfil(perfil) -> dict:
    """Esquema da decisão pela cadeia: o cliente manda o mesmo a todos os provedores, então a cadeia não mistura."""
    tipos = {p.kind for p in perfil.providers}
    if len(tipos) > 1:
        raise ValueError("cadeia mista de provedores: o agente precisa de só modelo local ou só nuvem")
    return ESQUEMA_LOCAL if not tipos or tipos == {"ollama"} else ESQUEMA


def ferramentas_padrao(buscar: Callable[[str], list[str]]) -> list[Ferramenta]:
    def busca(args: dict) -> dict:
        pergunta = str(args.get("pergunta") or "").strip()[:300]
        if not pergunta:
            return {"erro": "diga a pergunta"}
        try:
            return {"trechos": [t[:1200] for t in buscar(pergunta)[:4]]}
        except Exception as exc:  # índice fora do ar vira observação, não queda da execução
            return {"erro": f"busca indisponível ({type(exc).__name__})"}
    return [
        Ferramenta("buscar_notas", ToolClass.READ, 'busca nas notas do mantenedor; argumentos {"pergunta": "..."}',
                   executar=busca),
        Ferramenta("avisar_mantenedor", ToolClass.EXTERNAL_SEND,
                   'manda uma mensagem curta (até 500 caracteres) ao mantenedor no Telegram; argumentos {"texto": "..."}',
                   efeito=EFEITO_MENSAGEM),
    ]


def gasto_desde(db_path: Path, inicio: str) -> float:
    """O que as execuções gastaram desde *inicio* (liquidado pelo real, incerto pelo estimado)."""
    return _gasto(db_path, inicio)


def gasto_de_hoje(db_path: Path, agora: datetime) -> float:
    return gasto_desde(db_path, agora.strftime("%Y-%m-%dT00:00:00"))


def _gasto(db_path: Path, inicio: str = "", demanda: Optional[str] = None, tipo: Optional[str] = None) -> float:
    sql = ("SELECT COALESCE(SUM(r.real), 0) FROM reservas r LEFT JOIN execucoes e ON e.id = r.execucao_id"
           " WHERE r.status IN ('liquidada', 'incerta') AND r.criada >= ?")
    args: list = [inicio]
    if demanda is not None:
        sql += " AND e.demanda = ?"
        args.append(demanda)
    if tipo is not None:
        sql += " AND e.tipo = ?"
        args.append(tipo)
    c = banco.conectar(db_path)
    try:
        return float(c.execute(sql, args).fetchone()[0])
    finally:
        c.close()


def gasto_agrupado(db_path: Path, coluna: str, inicio: str = "") -> dict[str, float]:
    """Gasto das reservas por `demanda` ou por `tipo` de execução (mesma conta de `_gasto`), sem as de demanda vazia."""
    assert coluna in ("demanda", "tipo")
    c = banco.conectar(db_path)
    try:
        linhas = c.execute(f"SELECT e.{coluna}, COALESCE(SUM(r.real), 0) FROM reservas r JOIN execucoes e ON e.id = r.execucao_id"
                           f" WHERE r.status IN ('liquidada', 'incerta') AND r.criada >= ? AND e.{coluna} != ''"
                           f" GROUP BY e.{coluna}", (inicio,)).fetchall()
    finally:
        c.close()
    return {k: float(v) for k, v in linhas}


def sincronizar_gasto(db_path: Path, tracker, agora: datetime) -> int:
    """Copia ao tracker do perfil o gasto das reservas do mês que ele ainda não tem (pela chave): um teto só."""
    c = banco.conectar(db_path)
    try:
        linhas = c.execute("SELECT chave, real, criada FROM reservas WHERE status IN ('liquidada', 'incerta')"
                           " AND criada >= ?", (agora.strftime("%Y-%m-01T00:00:00"),)).fetchall()
    finally:
        c.close()
    ja = tracker.usd_por_trace([k for k, _, _ in linhas])
    novas = [(k, real, criada) for k, real, criada in linhas if k not in ja]
    for chave, real, criada in novas:
        tracker.record(CostRecord(model="agente", tier="cloud", tokens_in=0, tokens_out=0, ms=0,
                                  paid_equivalent_usd=float(real), provider="huggsos", actual_usd=float(real)),
                       envelope_id=chave, trace_id=chave, task="agente", sender="huggsos", ts=criada)
    return len(novas)


def disponivel(db_path: Path, tracker, agora: datetime, demanda: str = "", tipo: str = TIPO) -> float:
    """O menor entre o que sobra no dia e no mês do perfil, no teto da demanda e no teto do agente hoje.

    Sem orçamento no perfil, nada pago passa sozinho (0): cada chamada pede o ok. O gasto das execuções entra no
    tracker antes (`sincronizar_gasto`), e por isso não é descontado de novo aqui.
    """
    if tracker is None:
        return 0.0
    try:
        sincronizar_gasto(db_path, tracker, agora)
    except Exception:  # sem saber o gasto, nada pago passa sozinho: o passo para e pede o ok
        logger.exception("não deu para copiar o gasto ao tracker")
        return 0.0
    st, cfg = tracker.status(), tracker.config
    limites = [st.daily_remaining, st.monthly_remaining,
               cfg.por_agente_dia_usd - _gasto(db_path, agora.strftime("%Y-%m-%dT00:00:00"), tipo=tipo)]
    if demanda:
        limites.append(cfg.por_demanda_usd - _gasto(db_path, demanda=demanda))
    return max(0.0, min(limites))


def preco_da_chamada(cliente, feito) -> float:
    """US$ de uma chamada pela tabela (por milhão de tokens) do provedor que respondeu; sem provedor, 0."""
    spec = getattr(cliente, "last_provider", None)
    preco = getattr(spec, "price", None) or {}
    return (feito.tokens_in * float(preco.get("input", 0)) + feito.tokens_out * float(preco.get("output", 0))) / 1e6


def pedir(db_path: Path, objetivo: str, agora: datetime, demanda: str = "") -> int:
    objetivo = (objetivo or "").strip()
    if not objetivo:
        raise ValueError("diga o objetivo")
    return Execucoes(db_path).criar(TIPO, agora, demanda=demanda, checkpoint={"objetivo": objetivo[:1000]})


def rodar_uma(db_path: Path, dono: str, fabricar: Callable[[str], Agente], tracker,
              agora: Callable[[], datetime] = lambda: datetime.now(timezone.utc)) -> Optional[Execucao]:
    """Toma uma execução do agente (nova ou aprovada) e roda até parar; None se não há nenhuma ou se está pausado."""
    if pausa.pausado(db_path):
        return None
    ex = Execucoes(db_path).tomar(dono, agora(), tipos={TIPO})
    if ex is None:
        return None
    agente = fabricar(str(ex.checkpoint.get("objetivo") or ""))
    return motor.rodar(db_path, ex.id, dono, agente.proximo,
                       lambda: disponivel(db_path, tracker, agora(), ex.demanda, ex.tipo), agora=agora)
