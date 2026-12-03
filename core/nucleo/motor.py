"""Motor de passos: roda uma execução passo a passo, gravando checkpoint, liquidação e intenções juntos.

Um passo pago reserva a estimativa (transação própria) antes de chamar. Ao voltar de uma queda, reserva aberta
sem o passo no checkpoint quer dizer que a chamada pode ter acontecido: a execução para em
`aguardando_aprovacao` e nada se repete sem o mantenedor. Efeito externo só sai como intenção na outbox,
gravada na transação do checkpoint: nunca duas vezes, nunca sem o checkpoint.

Toda parada grava, na mesma transação, o pedido de ok (`aprovacoes`, tipo `acao`) e a intenção do aviso que o
despachante entrega pelo Telegram. `responder` aplica a resposta do link: aprovada religa a execução (o passo
parado passa a valer acima do limite e, se parou por queda, a reserva aberta vira `incerta`); recusada encerra.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

from core.confirmacoes import Confirmacoes
from core.nucleo import banco, outbox, reservas
from core.nucleo.execucoes import Estado, Execucao, Execucoes, TransicaoInvalida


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
    pede_aprovacao: bool = False  # envio externo e afins: para antes de rodar até o ok do mantenedor
    descricao: str = ""  # o que o mantenedor lê no pedido


def _agora() -> datetime:
    return datetime.now(timezone.utc)


def _chave(ex_id: int, passo: str) -> str:
    return f"exec:{ex_id}:{passo}"


def _parar(exs: Execucoes, ex: Execucao, dono: str, passo: Passo, por: str, motivo: str, agora: datetime) -> Execucao:
    """Para em aguardando_aprovacao com o pedido de ok e o aviso, numa transação."""
    descricao = f"{passo.descricao or passo.nome}: {motivo}"

    def pedir(c):
        aid = Confirmacoes.pedir_acao(c, descricao, agora, execucao_id=ex.id, demanda=ex.demanda,
                                      efeito=passo.nome, custo=passo.estimativa_usd)
        outbox.enfileirar(c, outbox.AVISO, f"aprovacao:{aid}", "no_maximo_uma",
                          {"aprovacao_id": aid, "modelo": "acao", "demanda": ex.demanda or f"EXE-{ex.id}",
                           "titulo": descricao, "trilha": ""}, agora, ex.id)
    checkpoint = {**ex.checkpoint, "_parado": {"passo": passo.nome, "por": por}}
    return exs.mudar(ex.id, Estado.AGUARDANDO_APROVACAO, dono, agora, motivo=motivo, checkpoint=checkpoint,
                     dono=dono, efeitos=pedir)


def responder(db_path: Path, execucao_id: int, resposta: str, quem: str, agora: datetime) -> Execucao:
    """Aplica a resposta do mantenedor a uma execução parada; outra instância a toma depois com `tomar`."""
    exs = Execucoes(db_path)
    ex = exs.ler(execucao_id)
    if ex.estado != Estado.AGUARDANDO_APROVACAO:
        raise TransicaoInvalida(f"execução {execucao_id} não espera aprovação ({ex.estado.value})")
    parado = ex.checkpoint.get("_parado") or {}
    passo = parado.get("passo", "")
    chave = _chave(execucao_id, passo)
    cp = {k: v for k, v in ex.checkpoint.items() if k != "_parado"}
    if resposta == "aprovada":
        cp["_liberados"] = sorted(set(cp.get("_liberados", [])) | {passo})

        def soltar(c):
            if parado.get("por") == "queda":  # a chamada pode ter saído: fica registrada como incerta
                c.execute("UPDATE reservas SET status = 'incerta', chave = chave || ':incerta:' || id,"
                          " atualizada = ? WHERE chave = ? AND status = 'reservada'", (agora.isoformat(), chave))
        return exs.mudar(execucao_id, Estado.EM_EXECUCAO, quem, agora, motivo="aprovada", checkpoint=cp,
                         efeitos=soltar)
    if resposta == "recusada":
        return exs.mudar(execucao_id, Estado.RECUSADA, quem, agora, motivo="recusada", checkpoint=cp,
                         efeitos=lambda c: reservas.devolver(c, chave, agora))
    raise ValueError("resposta deve ser aprovada ou recusada")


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
        liberado = proximo.nome in ex.checkpoint.get("_liberados", [])
        if proximo.pede_aprovacao and not liberado:
            return _parar(exs, ex, dono, proximo, "acao", "precisa do seu ok antes de rodar", agora())
        if proximo.estimativa_usd > 0:
            c = banco.conectar(db_path)
            try:
                aberta = reservas.status(c, chave)
            finally:
                c.close()
            if aberta == "reservada":
                return _parar(exs, ex, dono, proximo, "queda",
                              "a chamada paga pode ter acontecido antes da queda", agora())
            limite = float("inf") if liberado else disponivel_usd
            try:
                exs.salvar(execucao_id, dono, ex.checkpoint, agora(), efeitos=lambda c: reservas.reservar(
                    c, chave, proximo.estimativa_usd, limite, agora(), execucao_id))
            except reservas.OrcamentoInsuficiente as exc:
                return _parar(exs, ex, dono, proximo, "orcamento", f"orçamento: {exc}", agora())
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
