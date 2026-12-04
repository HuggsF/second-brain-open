"""Despachante: lê os eventos novos e, quando uma triagem chega pendente, pede a confirmação ao mantenedor.

Pela outbox (Fase 4): o pedido de aprovação, a intenção do aviso, o evento `confirmacao.pedida` e a posição do
consumidor são gravados numa transação só. A entrega vem depois: o código do link nasce na hora de enviar;
se o aviso não sai, o código some e a próxima volta tenta com outro; se a resposta do Telegram se perde, a
intenção fica `incerto` e não sai de novo (no máximo uma vez, ADR-006, canal na ADR-007). Uma versão que já
tem pedido aberto não gera outro.
"""
from __future__ import annotations

from datetime import datetime
from typing import Callable

from core.agente.servico import EFEITO_MENSAGEM
from core.briefing import EFEITO_BRIEFING, EFEITO_TEXTO
from core.avisos import MODELOS, AvisoFalhou, AvisoIncerto, texto_do_aviso
from core.confirmacoes import CodigoVencido, Confirmacoes, versao
from core.eventos import Eventos, confirmar_em, registrar_em
from core.nucleo import banco, motor
from core.nucleo.outbox import AVISO, NaoSaiu, Outbox, TalvezSaiu, enfileirar

CONSUMIDOR = "despachante"
EFEITO = AVISO


def _triagem_pendente(svc, demanda_id: str):
    d = svc.get_demand(demanda_id)
    triagem = (d.artefacts or {}).get("triagem") if d else None
    if not isinstance(triagem, dict) or str(triagem.get("aprovada_por") or "").strip():
        return None, None
    return d, triagem


def enfileirar_eventos(svc, eventos: Eventos, confirmacoes: Confirmacoes, db_path, agora: datetime) -> int:
    tratados = 0
    for ev in eventos.pendentes(CONSUMIDOR):
        d, triagem = (None, None)
        if ev.tipo == "artefato.entregue" and ev.dados.get("artefato") == "triagem":
            d, triagem = _triagem_pendente(svc, ev.demanda)
        c = banco.conectar(db_path)
        try:
            with c:
                c.execute("BEGIN IMMEDIATE")
                if d is not None and not confirmacoes.aberto(d.id, "triagem", versao(triagem), agora):
                    id = Confirmacoes.pedir_em(c, d.id, "triagem", ev.id, versao(triagem), agora, efeito=EFEITO)
                    trilha = str(triagem.get("trilha") or triagem.get("trilha_sugerida") or "")
                    enfileirar(c, EFEITO, f"aprovacao:{id}", "no_maximo_uma",
                               {"aprovacao_id": id, "modelo": "triagem", "demanda": d.id,
                                "titulo": d.title, "trilha": trilha}, agora)
                    registrar_em(c, d.id, "confirmacao.pedida", CONSUMIDOR,
                                 {"tipo_confirmacao": "triagem", "evento_origem": ev.id}, agora)
                confirmar_em(c, CONSUMIDOR, ev.id)
        finally:
            c.close()
        tratados += 1
    return tratados


def entregador(confirmacoes: Confirmacoes, enviar_aviso: Callable, link_base: str, agora: datetime):
    def entregar(it) -> None:
        dd = it.dados
        try:
            codigo = confirmacoes.armar(dd["aprovacao_id"], agora)
        except Exception as exc:  # vencido ou já respondido: não há o que avisar
            raise NaoSaiu(f"pedido {dd['aprovacao_id']} sem link possível ({type(exc).__name__})") from None
        link = f"{link_base.rstrip('/')}/confirmar/{codigo}"
        texto = texto_do_aviso(dd["modelo"], dd["demanda"], dd["titulo"], dd["trilha"], link)
        try:
            enviar_aviso(texto, botao=("Abrir e confirmar", link))
        except AvisoFalhou as exc:
            confirmacoes.desarmar(dd["aprovacao_id"])
            raise NaoSaiu(f"{dd['demanda']}: {exc}") from None
        except AvisoIncerto as exc:
            raise TalvezSaiu(f"{dd['demanda']}: {exc}") from None
    return entregar


def entregador_de_mensagem(enviar_aviso: Callable):
    """Mensagem do agente ao mantenedor (já aprovada por ele na execução): texto puro, sem link."""
    def entregar(it) -> None:
        texto = MODELOS["mensagem"].format(texto=str(it.dados.get("texto") or "")[:500])
        try:
            enviar_aviso(texto)
        except AvisoFalhou as exc:
            raise NaoSaiu(str(exc)) from None
        except AvisoIncerto as exc:
            raise TalvezSaiu(str(exc)) from None
    return entregar


def entregador_de_texto(enviar_aviso: Callable, limite: int = 3500):
    """Texto que sai como está (relatório semanal, resposta da ponte); `responder_a` cita a mensagem do mantenedor."""
    def entregar(it) -> None:
        try:
            mid = it.dados.get("responder_a")
            texto = str(it.dados.get("texto") or "")[:limite]
            enviar_aviso(texto, responder_a=mid) if isinstance(mid, int) else enviar_aviso(texto)
        except AvisoFalhou as exc:
            raise NaoSaiu(str(exc)) from None
        except AvisoIncerto as exc:
            raise TalvezSaiu(str(exc)) from None
    return entregar


def entregador_de_briefing(confirmacoes: Confirmacoes, enviar_aviso: Callable, link_base: str, agora: datetime):
    """Briefing do dia com o link de avaliação, cujo código nasce aqui (como no aviso de triagem)."""
    def entregar(it) -> None:
        dd = it.dados
        texto = str(dd.get("texto") or "")[:3500]
        botao = None
        if dd.get("itens"):
            try:
                codigo = confirmacoes.armar(dd["aprovacao_id"], agora)
            except CodigoVencido:
                codigo = None  # o briefing atrasou mais que o prazo do link: sai sem avaliação
            except Exception as exc:
                raise NaoSaiu(f"briefing sem link possível ({type(exc).__name__})") from None
            if codigo:
                link = f"{link_base.rstrip('/')}/confirmar/{codigo}"
                texto, botao = f"{texto}\n\nAvaliar: {link}", ("Avaliar o briefing", link)
        try:
            enviar_aviso(texto, botao=botao) if botao else enviar_aviso(texto)
        except AvisoFalhou as exc:
            if botao:
                confirmacoes.desarmar(dd["aprovacao_id"])
            raise NaoSaiu(str(exc)) from None
        except AvisoIncerto as exc:
            raise TalvezSaiu(str(exc)) from None
    return entregar


def processar(svc, eventos: Eventos, confirmacoes: Confirmacoes, enviar_aviso: Callable, link_base: str,
              agora: datetime, relatar: Callable[[str], None] = lambda m: None) -> int:
    """Um ciclo: enfileira o que os eventos pedem e entrega o que está na outbox. Devolve os eventos tratados."""
    db_path = svc.db_path
    tratados = enfileirar_eventos(svc, eventos, confirmacoes, db_path, agora)
    vencidas = motor.expirar_paradas(db_path, agora)
    if vencidas:
        relatar(f"{vencidas} execução(ões) parada(s) expirada(s): o pedido de ok venceu")
    Outbox(db_path).entregar({EFEITO: entregador(confirmacoes, enviar_aviso, link_base, agora),
                              EFEITO_MENSAGEM: entregador_de_mensagem(enviar_aviso),
                              EFEITO_BRIEFING: entregador_de_briefing(confirmacoes, enviar_aviso, link_base, agora),
                              EFEITO_TEXTO: entregador_de_texto(enviar_aviso)}, agora, relatar)
    return tratados
