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

import threading
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Iterator, Optional

from core import pausa
from core.confirmacoes import Confirmacoes
from core.nucleo import banco, outbox, reservas
from core.nucleo.execucoes import LEASE, Estado, Execucao, Execucoes, LeasePerdido, TransicaoInvalida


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


def _incerta(c, chave: str, agora: datetime) -> None:
    """A chamada pode ter saído: a reserva conta como gasta pelo estimado e sai do caminho de uma nova."""
    c.execute("UPDATE reservas SET status = 'incerta', real = estimado, chave = chave || ':incerta:' || id,"
              " atualizada = ? WHERE chave = ? AND status = 'reservada'", (agora.isoformat(timespec="seconds"), chave))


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
    return exs.mudar(ex.id, Estado.AGUARDANDO_APROVACAO, dono, agora, motivo=descricao, checkpoint=checkpoint,
                     dono=dono, efeitos=pedir)


def responder(db_path: Path, execucao_id: int, resposta: str, quem: str, agora: datetime,
              codigo: Optional[str] = None, motivo: str = "", passo_esperado: Optional[str] = None) -> Execucao:
    """Aplica a resposta do mantenedor a uma execução parada; outra instância a toma depois com `tomar`.

    Com *codigo*, a resposta do link é gravada na mesma transação: ou as duas ficam, ou nenhuma.
    """
    exs = Execucoes(db_path)
    ex = exs.ler(execucao_id)
    if ex.estado != Estado.AGUARDANDO_APROVACAO:
        raise TransicaoInvalida(f"execução {execucao_id} não espera aprovação ({ex.estado.value})")
    parado = ex.checkpoint.get("_parado") or {}
    passo = parado.get("passo", "")
    if passo_esperado is not None and passo_esperado != passo:
        raise TransicaoInvalida(f"a execução {execucao_id} agora espera outro passo ({passo})")
    chave = _chave(execucao_id, passo)
    cp = {k: v for k, v in ex.checkpoint.items() if k != "_parado"}
    por = parado.get("por")
    if resposta not in ("aprovada", "recusada"):
        raise ValueError("resposta deve ser aprovada ou recusada")
    if resposta == "aprovada":
        # o ok vale só para o motivo da parada: aprovar um envio não tira o teto de orçamento
        lista = {"acao": "_aprovados", "orcamento": "_sem_teto"}.get(por)
        if lista:
            cp[lista] = sorted(set(cp.get(lista, [])) | {passo})

    def aplicar(c):
        if codigo is not None:
            Confirmacoes.responder_em(c, codigo, resposta, motivo, agora)
        else:  # resposta pelo painel: o link aberto da mesma parada morre junto
            c.execute("UPDATE aprovacoes SET respondida_em = ?, resposta = ?, motivo = ?, quem = ? WHERE execucao_id = ?"
                      " AND respondida_em IS NULL", (agora.isoformat(timespec="seconds"), resposta, motivo, quem,
                                                     execucao_id))
        if por == "queda":
            _incerta(c, chave, agora)
        else:
            reservas.devolver(c, chave, agora)
    para = Estado.EM_EXECUCAO if resposta == "aprovada" else Estado.RECUSADA
    return exs.mudar(execucao_id, para, quem, agora, motivo=resposta, checkpoint=cp, efeitos=aplicar,
                     checkpoint_lido=ex.checkpoint)


def expirar_paradas(db_path: Path, agora: datetime) -> int:
    """Execuções paradas cujo pedido de ok venceu sem resposta passam a expirada; a reserva não fica presa."""
    c = banco.conectar(db_path)
    try:
        ids = [r[0] for r in c.execute(
            "SELECT id FROM execucoes e WHERE estado = 'aguardando_aprovacao' AND NOT EXISTS (SELECT 1 FROM aprovacoes a"
            " WHERE a.execucao_id = e.id AND a.respondida_em IS NULL AND a.expira > ?)",
            (agora.isoformat(timespec="seconds"),))]
    finally:
        c.close()
    exs = Execucoes(db_path)
    n = 0
    for id in ids:
        ex = exs.ler(id)
        parado = ex.checkpoint.get("_parado") or {}
        chave = _chave(id, parado.get("passo", ""))

        def soltar(c, chave=chave, por=parado.get("por")):
            (_incerta if por == "queda" else reservas.devolver)(c, chave, agora)
        try:
            exs.mudar(id, Estado.EXPIRADA, "sistema", agora, motivo="pedido de ok venceu sem resposta", efeitos=soltar)
            n += 1
        except TransicaoInvalida:  # respondida no meio da varredura
            pass
    return n


@contextmanager
def _batida(exs: Execucoes, execucao_id: int, dono: str, agora: Callable[[], datetime],
            lease: timedelta) -> Iterator[None]:
    """Renova o lease a cada terço dele enquanto o passo roda; perdido, só para (o `salvar` seguinte recusa)."""
    parar = threading.Event()

    def bater():
        while not parar.wait(lease.total_seconds() / 3):
            try:
                exs.renovar(execucao_id, dono, agora(), lease)
            except LeasePerdido:
                return

    t = threading.Thread(target=bater, name=f"batida-{execucao_id}", daemon=True)
    t.start()
    try:
        yield
    finally:
        parar.set()
        t.join()


def rodar(db_path: Path, execucao_id: int, dono: str,
          passos: list[Passo] | Callable[[dict], Optional[Passo]], disponivel_usd: float | Callable[[], float],
          agora: Callable[[], datetime] = _agora, gancho: Callable[[str], None] = lambda ponto: None,
          *, lease: timedelta = LEASE) -> Execucao:
    """Roda até concluir, parar para aprovação ou falhar. Quem chama já tomou a execução (lease em *dono*).

    O custo de cada passo pago fica em `reservas` (liquidada pelo real, incerta pelo estimado), na transação do
    checkpoint; quem soma o gasto lê dali. *passos* pode ser uma função do checkpoint que devolve o próximo passo
    (ou None para concluir): é assim que o agente ReAct decide o passo seguinte a partir do que já observou.
    """
    exs = Execucoes(db_path)
    while True:
        ex = exs.ler(execucao_id)
        if ex.estado != Estado.EM_EXECUCAO:
            return ex
        if pausa.pausado(db_path):  # o próximo passo espera /retomar; o lease volta para quem tomar depois
            exs.soltar(execucao_id, dono)
            return exs.ler(execucao_id)
        feitos = list(ex.checkpoint.get("_feitos", []))
        if callable(passos):
            proximo = passos(ex.checkpoint)
            if proximo is not None and proximo.nome in feitos:
                raise ValueError(f"passo {proximo.nome} repetido")
        else:
            proximo = next((p for p in passos if p.nome not in feitos), None)
        if proximo is None:
            return exs.mudar(execucao_id, Estado.CONCLUIDA, dono, agora(), dono=dono)
        chave = _chave(execucao_id, proximo.nome)
        if proximo.pede_aprovacao and proximo.nome not in ex.checkpoint.get("_aprovados", []):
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
            # relido a cada passo: o que a própria execução já liquidou sai do disponível
            atual = disponivel_usd() if callable(disponivel_usd) else disponivel_usd
            limite = float("inf") if proximo.nome in ex.checkpoint.get("_sem_teto", []) else atual
            try:
                exs.salvar(execucao_id, dono, ex.checkpoint, agora(), efeitos=lambda c: reservas.reservar(
                    c, chave, proximo.estimativa_usd, limite, agora(), execucao_id), lease=lease)
            except reservas.OrcamentoInsuficiente as exc:
                return _parar(exs, ex, dono, proximo, "orcamento", f"orçamento: {exc}", agora())
        gancho(f"antes:{proximo.nome}")
        try:
            with _batida(exs, execucao_id, dono, agora, lease):
                res = proximo.executar(dict(ex.checkpoint))
        except Exception as exc:
            def devolver(c):
                if proximo.estimativa_usd > 0:  # o erro pode ter vindo depois da chamada paga
                    _incerta(c, chave, agora())
            return exs.mudar(execucao_id, Estado.FALHOU, dono, agora(), dono=dono, efeitos=devolver,
                             motivo=f"passo {proximo.nome}: {type(exc).__name__}")
        gancho(f"depois:{proximo.nome}")
        novo = {**ex.checkpoint, **res.checkpoint, "_feitos": feitos + [proximo.nome]}

        def gravar(c, res=res, chave=chave, passo=proximo):
            if passo.estimativa_usd > 0:
                reservas.liquidar(c, chave, res.custo_real, agora())
            for i in res.intencoes:
                outbox.enfileirar(c, i.efeito, f"{chave}{i.sufixo}", i.entrega, i.dados, agora(), execucao_id)
        exs.salvar(execucao_id, dono, novo, agora(), efeitos=gravar, lease=lease)
        gancho(f"gravado:{proximo.nome}")
