"""Despachante: lê os eventos novos e, quando uma triagem chega pendente, pede a confirmação ao mantenedor.

Entrega no máximo uma vez por versão da triagem (ADR-006, canal na ADR-007): o pedido é gravado antes do aviso; se o aviso
falha antes de sair, o pedido é apagado e o evento fica para o ciclo seguinte; se a resposta do Telegram
se perde, o pedido fica (a mensagem pode ter saído) e o problema vai para o log. Uma versão que já tem
link aberto não gera outro aviso, nem quando a mesma triagem é gravada duas vezes.
"""
from __future__ import annotations

from datetime import datetime
from typing import Callable

from core.avisos import AvisoFalhou, AvisoIncerto, texto_do_aviso
from core.confirmacoes import Confirmacoes, novo_codigo, versao
from core.eventos import Eventos

CONSUMIDOR = "despachante"


def _triagem_pendente(svc, demanda_id: str):
    d = svc.get_demand(demanda_id)
    triagem = (d.artefacts or {}).get("triagem") if d else None
    if not isinstance(triagem, dict) or str(triagem.get("aprovada_por") or "").strip():
        return None, None
    return d, triagem


def processar(svc, eventos: Eventos, confirmacoes: Confirmacoes, enviar_aviso: Callable[[str], None],
              link_base: str, agora: datetime, relatar: Callable[[str], None] = lambda m: None) -> int:
    tratados = 0
    for ev in eventos.pendentes(CONSUMIDOR):
        if ev.tipo == "artefato.entregue" and ev.dados.get("artefato") == "triagem":
            d, triagem = _triagem_pendente(svc, ev.demanda)
            if d is not None and not confirmacoes.aberto(d.id, "triagem", versao(triagem), agora):
                codigo = confirmacoes.pedir(d.id, "triagem", ev.id, versao(triagem), agora, codigo=novo_codigo())
                trilha = str(triagem.get("trilha") or triagem.get("trilha_sugerida") or "")
                texto = texto_do_aviso("triagem", d.id, d.title, trilha, f"{link_base.rstrip('/')}/confirmar/{codigo}")
                try:
                    enviar_aviso(texto)
                except AvisoFalhou as exc:
                    confirmacoes.descartar(codigo)
                    relatar(f"{d.id}: aviso não saiu, tento no próximo ciclo ({exc})")
                    return tratados
                except AvisoIncerto as exc:
                    relatar(f"{d.id}: aviso talvez tenha saído; não repito ({exc})")
                eventos.registrar(d.id, "confirmacao.pedida", CONSUMIDOR,
                                  {"tipo_confirmacao": "triagem", "evento_origem": ev.id}, agora)
        eventos.confirmar_ate(CONSUMIDOR, ev.id)
        tratados += 1
    return tratados
