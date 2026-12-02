"""Aviso ao mantenedor pelo WhatsApp, através da Evolution API que roda na própria VPS (ADR-006).

Um destinatário só, lido de variável; texto só dos modelos daqui; a Evolution só em loopback. A chave
fica num arquivo fora do repositório, e nenhuma mensagem de erro repete a chave ou o número.
"""
from __future__ import annotations

import os
import re
from pathlib import Path
from urllib.parse import urlsplit

import httpx

MODELOS = {"triagem": "{id} · {titulo}: triagem pronta, trilha sugerida {trilha}. Abrir: {link}"}
_LOOPBACK = {"127.0.0.1", "localhost", "::1"}
_INSTANCIA = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


class AvisoFalhou(Exception):
    """O aviso não saiu: dá para tentar de novo sem risco de repetir."""


class AvisoIncerto(Exception):
    """O pedido chegou à Evolution, mas a resposta se perdeu: a mensagem pode ter saído."""


def texto_do_aviso(tipo: str, id: str, titulo: str, trilha: str, link: str) -> str:
    return MODELOS[tipo].format(id=id, titulo=(titulo or "")[:80], trilha=trilha or "a escolher", link=link)


def _variavel(nome: str) -> str:
    valor = os.environ.get(nome, "").strip()
    if not valor:
        raise AvisoFalhou(f"variável {nome} ausente")
    return valor


def enviar(texto: str, cliente: httpx.Client | None = None) -> None:
    url = _variavel("EVOLUTION_URL").rstrip("/")
    partes = urlsplit(url)
    if partes.scheme not in ("http", "https") or partes.hostname not in _LOOPBACK:
        raise AvisoFalhou("EVOLUTION_URL tem de apontar para a própria máquina")
    instancia = _variavel("EVOLUTION_INSTANCIA")
    if not _INSTANCIA.match(instancia):
        raise AvisoFalhou("EVOLUTION_INSTANCIA com caracteres não aceitos")
    numero = _variavel("HUGGSOS_WHATSAPP_MANTENEDOR")
    try:
        chave = Path(_variavel("EVOLUTION_CHAVE_ARQUIVO")).read_text(encoding="utf-8").strip()
    except OSError:
        raise AvisoFalhou("arquivo da chave da Evolution ilegível") from None
    cliente = cliente or httpx.Client(timeout=30)
    try:
        resposta = cliente.post(f"{url}/message/sendText/{instancia}", headers={"apikey": chave},
                                json={"number": numero, "text": texto})
    except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout) as exc:
        raise AvisoFalhou(f"Evolution fora do ar ({type(exc).__name__})") from None
    except httpx.HTTPError as exc:
        raise AvisoIncerto(f"Evolution não respondeu depois do pedido ({type(exc).__name__})") from None
    finally:
        cliente.close()
    if not 200 <= resposta.status_code < 300:
        raise AvisoFalhou(f"Evolution respondeu {resposta.status_code}")
