"""Motor de passos: roda uma execução passo a passo, gravando checkpoint, liquidação e intenções juntos.

Um passo pago reserva a estimativa (transação própria) antes de chamar. Ao voltar de uma queda, reserva aberta
sem o passo no checkpoint quer dizer que a chamada pode ter acontecido: a execução para em
`aguardando_aprovacao` e nada se repete sem o mantenedor. Efeito externo só sai como intenção na outbox,
gravada na transação do checkpoint: nunca duas vezes, nunca sem o checkpoint.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

from core.nucleo import banco, outbox, reservas
from core.nucleo.execucoes import Estado, Execucao, Execucoes


@dataclass
class Intencao:
    efeito: str
    entrega: str
    dados: dict
    sufixo: str = ""  # para mais de uma intenção do mesmo passo


@dataclass
class Resultado:
    checkpoint: dict = field(default_factory=dict)
    custo_real: float = 0.0
    intencoes: list[Intencao] = field(default_factory=list)


@dataclass
class Passo:
    nome: str
    executar: Callable[[dict], Resultado]
    estimativa_usd: float = 0.0  # > 0: passo pago, com reserva antes da chamada


def _agora() -> datetime:
    return datetime.now(timezone.utc)


def _chave(ex_id: int, passo: str) -> str:
    return f"exec:{ex_id}:{passo}"


def rodar(db_path: Path, execucao_id: int, dono: str, passos: list[Passo], disponivel_usd: float,
          agora: Callable[[], datetime] = _agora, gancho: Callable[[str], None] = lambda ponto: None,
          registrar_custo: Optional[Callable[[str, float], None]] = None) -> Execucao:
    """Roda até concluir, parar para aprovação ou falhar. Quem chama já tomou a execução (lease em *dono*)."""
    exs = Execucoes(db_path)
    while True:
        ex = exs.ler(execucao_id)
        if ex.estado != Estado.EM_EXECUCAO:
            return ex
        feitos = list(ex.checkpoint.get("_feitos", []))
        proximo = next((p for p in passos if p.nome not in feitos), None)
        if proximo is None:
            return exs.mudar(execucao_id, Estado.CONCLUIDA, dono, agora(), dono=dono)
        chave = _chave(execucao_id, proximo.nome)
        if proximo.estimativa_usd > 0:
            c = banco.conectar(db_path)
            try:
                aberta = reservas.status(c, chave)
            finally:
                c.close()
            if aberta == "reservada":
                return exs.mudar(execucao_id, Estado.AGUARDANDO_APROVACAO, dono, agora(), dono=dono,
                                 motivo=f"a chamada paga do passo {proximo.nome} pode ter acontecido antes da queda")
            try:
                exs.salvar(execucao_id, dono, ex.checkpoint, agora(), efeitos=lambda c: reservas.reservar(
                    c, chave, proximo.estimativa_usd, disponivel_usd, agora(), execucao_id))
            except reservas.OrcamentoInsuficiente as exc:
                return exs.mudar(execucao_id, Estado.AGUARDANDO_APROVACAO, dono, agora(), dono=dono,
                                 motivo=f"orçamento: {exc}")
        gancho(f"antes:{proximo.nome}")
        try:
            res = proximo.executar(dict(ex.checkpoint))
        except Exception as exc:
            def devolver(c):
                if proximo.estimativa_usd > 0:
                    reservas.devolver(c, chave, agora())
            return exs.mudar(execucao_id, Estado.FALHOU, dono, agora(), dono=dono, efeitos=devolver,
                             motivo=f"passo {proximo.nome}: {type(exc).__name__}")
        gancho(f"depois:{proximo.nome}")
        novo = {**ex.checkpoint, **res.checkpoint, "_feitos": feitos + [proximo.nome]}

        def gravar(c, res=res, chave=chave, passo=proximo):
            if passo.estimativa_usd > 0:
                reservas.liquidar(c, chave, res.custo_real, agora())
            for i in res.intencoes:
                outbox.enfileirar(c, i.efeito, f"{chave}{i.sufixo}", i.entrega, i.dados, agora(), execucao_id)
        exs.salvar(execucao_id, dono, novo, agora(), efeitos=gravar)
        if proximo.estimativa_usd > 0 and registrar_custo:
            registrar_custo(chave, res.custo_real)
        gancho(f"gravado:{proximo.nome}")
