"""Despachante: lê os eventos novos e, quando uma triagem chega pendente, pede a confirmação ao mantenedor.

Só avança a posição depois de tratar o evento. Se o aviso falha, para ali e tenta de novo no ciclo
seguinte; o pedido de confirmação só é gravado depois do aviso sair, para não ficar link sem mensagem.
"""
from __future__ import annotations

from datetime import datetime
from typing import Callable

from core.avisos import AvisoFalhou, texto_do_aviso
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
              link_base: str, agora: datetime) -> int:
    tratados = 0
    for ev in eventos.pendentes(CONSUMIDOR):
        if ev.tipo == "artefato.entregue" and ev.dados.get("artefato") == "triagem":
            d, triagem = _triagem_pendente(svc, ev.demanda)
            if d is not None:
                codigo = novo_codigo()
                trilha = str(triagem.get("trilha") or triagem.get("trilha_sugerida") or "")
                texto = texto_do_aviso("triagem", d.id, d.title, trilha, f"{link_base.rstrip('/')}/confirmar/{codigo}")
                try:
                    enviar_aviso(texto)
                except AvisoFalhou:
                    return tratados
                confirmacoes.pedir(d.id, "triagem", ev.id, versao(triagem), agora, codigo=codigo)
                eventos.registrar(d.id, "confirmacao.pedida", CONSUMIDOR,
                                  {"tipo_confirmacao": "triagem", "evento_origem": ev.id}, agora)
        eventos.confirmar_ate(CONSUMIDOR, ev.id)
        tratados += 1
    return tratados
