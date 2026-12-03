"""Ligação do agente ReAct com o resto: ferramentas padrão, orçamento do dia e o executor que toma execuções."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

from core.agente.react import ESQUEMA, ESQUEMA_LOCAL, Agente, Ferramenta
from core.nucleo import banco, motor
from core.nucleo.execucoes import Execucao, Execucoes
from core.policy.classes import ToolClass

TIPO = "react"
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
    c = banco.conectar(db_path)
    try:
        return float(c.execute("SELECT COALESCE(SUM(real), 0) FROM reservas WHERE status IN ('liquidada', 'incerta')"
                               " AND criada >= ?", (inicio,)).fetchone()[0])
    finally:
        c.close()


def gasto_de_hoje(db_path: Path, agora: datetime) -> float:
    return gasto_desde(db_path, agora.strftime("%Y-%m-%dT00:00:00"))


def disponivel(db_path: Path, tracker, agora: datetime) -> float:
    """Sem orçamento no perfil, nada pago passa sozinho (0): cada chamada pede o ok.

    shortcut: o gasto do agente fica em `reservas` e sai daqui, mas não entra no tracker do perfil; as outras
    tarefas pagas do perfil não o enxergam. Gravar no tracker quando elas rodarem junto com o agente no VPS.
    """
    if tracker is None:
        return 0.0
    st = tracker.status()
    dia = st.daily_remaining - gasto_de_hoje(db_path, agora)
    mes = st.monthly_remaining - gasto_desde(db_path, agora.strftime("%Y-%m-01T00:00:00"))
    return max(0.0, min(dia, mes))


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
    """Toma uma execução do agente (nova ou aprovada) e roda até parar; None se não há nenhuma."""
    ex = Execucoes(db_path).tomar(dono, agora(), tipos={TIPO})
    if ex is None:
        return None
    agente = fabricar(str(ex.checkpoint.get("objetivo") or ""))
    return motor.rodar(db_path, ex.id, dono, agente.proximo, lambda: disponivel(db_path, tracker, agora()), agora=agora)
