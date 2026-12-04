"""Aviso ao mantenedor pelo Telegram, por um bot dele (ADR-007).

Um destinatário só, o chat lido de variável; texto só dos modelos daqui; o endereço do Bot API é fixo. O
token fica num arquivo fora do repositório e vai na URL, então nenhuma mensagem de erro nem log do httpx
repete o token ou o chat.
"""
from __future__ import annotations

import logging
import os
import re
from pathlib import Path

import httpx

MODELOS = {"triagem": "{id} · {titulo}: triagem pronta, trilha sugerida {trilha}. Abrir: {link}",
           "acao": "{id} · {titulo}: precisa do seu ok. Abrir: {link}",
           "mensagem": "Do agente: {texto}"}
_API = "https://api.telegram.org"
_TOKEN = re.compile(r"^\d{1,20}:[A-Za-z0-9_-]{30,64}$")
_CHAT = re.compile(r"^-?\d{1,20}$")
# o httpx registra a URL de cada pedido em INFO, e a URL do Bot API carrega o token
logging.getLogger("httpx").setLevel(logging.WARNING)


class AvisoFalhou(Exception):
    """O aviso não saiu: dá para tentar de novo sem risco de repetir."""


class AvisoIncerto(Exception):
    """O pedido chegou ao Telegram, mas a resposta se perdeu: a mensagem pode ter saído."""


def texto_do_aviso(tipo: str, id: str, titulo: str, trilha: str, link: str) -> str:
    return MODELOS[tipo].format(id=id, titulo=(titulo or "")[:80], trilha=trilha or "a escolher", link=link)


def _variavel(nome: str) -> str:
    valor = os.environ.get(nome, "").strip()
    if not valor:
        raise AvisoFalhou(f"variável {nome} ausente")
    return valor


def credenciais() -> tuple[str, str]:
    """(chat, token) do bot; o token nunca aparece em mensagem de erro."""
    chat = _variavel("HUGGSOS_TELEGRAM_CHAT")
    if not _CHAT.match(chat):
        raise AvisoFalhou("HUGGSOS_TELEGRAM_CHAT tem de ser o id numérico do chat")
    try:
        token = Path(_variavel("TELEGRAM_TOKEN_ARQUIVO")).read_text(encoding="utf-8").strip()
    except OSError:
        raise AvisoFalhou("arquivo do token do Telegram ilegível") from None
    if not _TOKEN.match(token):
        raise AvisoFalhou("o arquivo do token do Telegram não tem um token de bot")
    return chat, token


def enviar(texto: str, cliente: httpx.Client | None = None, botao: tuple[str, str] | None = None,
           responder_a: int | None = None) -> None:
    """*botao* (rótulo, https) vira um botão de link embaixo da mensagem; *responder_a* cita uma mensagem do chat."""
    chat, token = credenciais()
    corpo = {"chat_id": chat, "text": texto, "disable_web_page_preview": True}
    if isinstance(responder_a, int) and not isinstance(responder_a, bool):
        corpo["reply_parameters"] = {"message_id": responder_a, "allow_sending_without_reply": True}
    if botao:
        rotulo, url = botao
        if not url.startswith("https://"):
            raise AvisoFalhou("o botão do aviso só aceita https")
        corpo["reply_markup"] = {"inline_keyboard": [[{"text": rotulo[:64], "url": url}]]}
    cliente = cliente or httpx.Client(timeout=30)
    try:
        resposta = cliente.post(f"{_API}/bot{token}/sendMessage", json=corpo)
    except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout) as exc:
        raise AvisoFalhou(f"Telegram fora de alcance ({type(exc).__name__})") from None
    except httpx.HTTPError as exc:
        raise AvisoIncerto(f"Telegram não respondeu depois do pedido ({type(exc).__name__})") from None
    finally:
        cliente.close()
    if resposta.status_code >= 500:  # um proxy no caminho pode ter entregado e quebrado depois
        raise AvisoIncerto(f"Telegram respondeu {resposta.status_code}")
    if not 200 <= resposta.status_code < 300:
        raise AvisoFalhou(f"Telegram respondeu {resposta.status_code}")
    try:
        ok = resposta.json().get("ok") is True
    except ValueError:
        ok = False
    if not ok:  # 2xx sem "ok" legível: não dá para dizer que não saiu
        raise AvisoIncerto("Telegram não confirmou o envio")
