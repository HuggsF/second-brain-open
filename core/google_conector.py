"""Conector Google do HuggsOS: o sistema manda o link pelo Telegram, a pessoa autoriza só leitura de planilhas,
o Google devolve ao painel (/api/google/retorno) e a autorização fica num arquivo 0600 do runtime.

Precisa do cliente OAuth do tipo "Aplicativo da Web" criado pela pessoa no Google Cloud, baixado como JSON em
$RUNTIME/google-oauth-cliente.json, com o URI de redirecionamento <HUGGSOS_LINK_BASE>/api/google/retorno.
Nenhuma mensagem de erro repete o segredo do cliente, o código nem o token.
"""
from __future__ import annotations

import json
import os
import secrets
import time
from pathlib import Path
from urllib.parse import urlencode

import httpx

ESCOPO = "https://www.googleapis.com/auth/spreadsheets.readonly"
_AUTORIZAR = "https://accounts.google.com/o/oauth2/v2/auth"
_TOKEN = "https://oauth2.googleapis.com/token"
CLIENTE, AUTORIZACAO, PEDIDO, CONECTOU = ("google-oauth-cliente.json", "google-sinais-token.json",
                                          "google-oauth-pedido.json", "google-sinais-conectou")
VALIDADE_DO_LINK = 15 * 60


class ConectorFalhou(Exception):
    """O conector não conseguiu; a mensagem nunca carrega segredo."""


def _gravar_privado(caminho: Path, dados: dict) -> None:
    tmp = caminho.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(dados, f)
    os.chmod(tmp, 0o600)  # o umask do serviço não decide a permissão do segredo
    os.replace(tmp, caminho)


def _cliente(runtime: Path) -> tuple[str, str]:
    try:
        dados = json.loads((runtime / CLIENTE).read_text(encoding="utf-8"))
        web = dados.get("web") or dados.get("installed") or {}
        return web["client_id"], web["client_secret"]
    except (OSError, ValueError, KeyError):
        raise ConectorFalhou(f"cliente OAuth ilegível ou ausente em {runtime / CLIENTE}") from None


def link(runtime: Path, link_base: str) -> str:
    """Link de autorização com um estado de uso único que vale 15 min."""
    if not link_base.startswith("https://"):
        raise ConectorFalhou("HUGGSOS_LINK_BASE tem de começar com https://")
    cid, _ = _cliente(runtime)
    retorno = link_base.rstrip("/") + "/api/google/retorno"
    estado = secrets.token_urlsafe(24)
    _gravar_privado(runtime / PEDIDO, {"estado": estado, "retorno": retorno, "criado": int(time.time())})
    return _AUTORIZAR + "?" + urlencode({"client_id": cid, "redirect_uri": retorno, "response_type": "code",
                                         "scope": ESCOPO, "access_type": "offline", "prompt": "consent",
                                         "state": estado})


def concluir(runtime: Path, codigo: str, estado: str, cliente: httpx.Client | None = None) -> None:
    """Troca o código pela autorização; o pedido é apagado em qualquer caso (uso único)."""
    try:
        pedido = json.loads((runtime / PEDIDO).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise ConectorFalhou("nenhum link de conexão pendente; peça outro") from None
    (runtime / PEDIDO).unlink(missing_ok=True)
    if not secrets.compare_digest(str(pedido.get("estado", "")), estado or ""):
        raise ConectorFalhou("estado não confere; peça outro link")
    if time.time() - pedido.get("criado", 0) > VALIDADE_DO_LINK:
        raise ConectorFalhou("o link venceu; peça outro")
    cid, segredo = _cliente(runtime)
    corpo = {"code": codigo, "client_id": cid, "client_secret": segredo, "redirect_uri": pedido["retorno"],
             "grant_type": "authorization_code"}
    resposta = _post(corpo, cliente)
    if "refresh_token" not in resposta:
        raise ConectorFalhou("o Google não devolveu autorização permanente")
    _gravar_privado(runtime / AUTORIZACAO, {"refresh_token": resposta["refresh_token"]})
    (runtime / CONECTOU).touch()


def acesso(runtime: Path, cliente: httpx.Client | None = None) -> str:
    """Token de acesso curto a partir da autorização guardada."""
    try:
        refresh = json.loads((runtime / AUTORIZACAO).read_text(encoding="utf-8"))["refresh_token"]
    except (OSError, ValueError, KeyError):
        raise ConectorFalhou("Google não conectado") from None
    cid, segredo = _cliente(runtime)
    return _post({"refresh_token": refresh, "client_id": cid, "client_secret": segredo,
                  "grant_type": "refresh_token"}, cliente)["access_token"]


def _post(corpo: dict, cliente: httpx.Client | None) -> dict:
    cliente = cliente or httpx.Client(timeout=30)
    try:
        r = cliente.post(_TOKEN, data=corpo)
    except httpx.HTTPError as exc:
        raise ConectorFalhou(f"Google fora de alcance ({type(exc).__name__})") from None
    finally:
        cliente.close()
    if r.status_code != 200:
        erro = ""
        try:
            erro = str(r.json().get("error", ""))[:40]  # só o código do erro, ex.: invalid_grant
        except ValueError:
            pass
        raise ConectorFalhou(f"Google recusou ({r.status_code} {erro})".rstrip())
    return r.json()
