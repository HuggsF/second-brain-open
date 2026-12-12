"""Canal de sinais do HuggsOS: linha nova na aba `sinais` da planilha pessoal vira UM aviso no Telegram.

O Telegram só notifica; o registro segue na planilha, e este módulo nunca escreve nela. Sinal informa estado,
nunca autoriza ação. A última linha avisada fica num arquivo de estado, então uma leitura repetida não reenvia.
A planilha é lida com uma conta de serviço do Google, só leitura; a chave fica num arquivo fora do repositório.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Callable

import httpx

ABA = "sinais"
COLUNAS = ("data_recife", "de", "para", "sinal", "referencia", "decisao_hugo_literal", "registrado_por_muse")
_ESCOPO = "https://www.googleapis.com/auth/spreadsheets.readonly"
_SHEETS = "https://sheets.googleapis.com/v4/spreadsheets"


class LeituraFalhou(Exception):
    """A planilha não foi lida; nada foi avisado nem o estado mudou."""


def texto(n: int, linha: dict) -> str:
    ref = " ".join((linha.get("referencia") or "").split())
    if len(ref) > 80:
        ref = ref[:79].rstrip() + "…"
    hora = (linha.get("data_recife") or "").strip()[11:16] or "??:??"
    de, para = ((linha.get(c) or "").strip().capitalize() for c in ("de", "para"))
    return (f"{(linha.get('sinal') or '').strip()} {de} para {para} — {ref} ({hora} Recife). "
            f"Registro na planilha pessoal, linha {n}.")


def linhas(valores: list[list[str]]) -> list[tuple[int, dict]]:
    """[(número da linha na planilha, {coluna: valor})]; a linha 1 é o cabeçalho, linha vazia não conta."""
    if not valores:
        return []
    cabecalho = [c.strip() for c in valores[0]]
    faltam = [c for c in ("data_recife", "de", "para", "sinal", "referencia") if c not in cabecalho]
    if faltam:
        raise LeituraFalhou(f"cabeçalho da aba {ABA} sem {', '.join(faltam)}")
    saida = []
    for i, valores_linha in enumerate(valores[1:], start=2):
        if any((v or "").strip() for v in valores_linha):
            saida.append((i, dict(zip(cabecalho, valores_linha))))
    return saida


def ler_estado(caminho: Path) -> int | None:
    try:
        return int(caminho.read_text(encoding="utf-8").strip())
    except FileNotFoundError:
        return None
    except ValueError:
        raise LeituraFalhou(f"estado ilegível em {caminho}") from None


def gravar_estado(caminho: Path, n: int) -> None:
    tmp = caminho.with_suffix(caminho.suffix + ".tmp")
    tmp.write_text(f"{n}\n", encoding="utf-8")
    os.replace(tmp, caminho)  # atômico: uma queda no meio não deixa estado pela metade


def avisar(todas: list[tuple[int, dict]], estado: Path, enviar: Callable[[str], None],
           desde: int | None = None) -> list[str]:
    """Avisa cada linha depois da última avisada, em ordem, gravando o estado a cada aviso.

    Sem estado e sem *desde*, só marca a última linha atual (não despeja o histórico no Telegram).
    Aviso incerto conta como avisado: preferimos perder um aviso a mandar duplicado.
    """
    from core.avisos import AvisoIncerto
    ultima = ler_estado(estado)
    if ultima is None and desde is None:
        if todas:
            gravar_estado(estado, todas[-1][0])
        return []
    if desde is not None:
        ultima = desde
    saidas = []
    for n, linha in todas:
        if n <= ultima:
            continue
        msg = texto(n, linha)
        try:
            enviar(msg)
        except AvisoIncerto:
            gravar_estado(estado, n)
            raise
        gravar_estado(estado, n)
        saidas.append(msg)
    return saidas


def ler_planilha(planilha: str, chave_arquivo: Path, cliente: httpx.Client | None = None) -> list[list[str]]:
    """Valores da aba (A:G) pela conta de serviço; erro sem chave nem token na mensagem."""
    import jwt
    try:
        chave = json.loads(Path(chave_arquivo).read_text(encoding="utf-8"))
        email, privada, uri = chave["client_email"], chave["private_key"], chave["token_uri"]
    except (OSError, ValueError, KeyError):
        raise LeituraFalhou("arquivo da conta de serviço ilegível") from None
    agora = int(time.time())
    assinatura = jwt.encode({"iss": email, "scope": _ESCOPO, "aud": uri, "iat": agora, "exp": agora + 600},
                            privada, algorithm="RS256")
    cliente = cliente or httpx.Client(timeout=30)
    try:
        r = cliente.post(uri, data={"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                                    "assertion": assinatura})
        if r.status_code != 200:
            raise LeituraFalhou(f"Google recusou a conta de serviço ({r.status_code})")
        return ler_aba(planilha, r.json()["access_token"], cliente)
    except httpx.HTTPError as exc:
        raise LeituraFalhou(f"Google fora de alcance ({type(exc).__name__})") from None
    finally:
        cliente.close()


def ler_aba(planilha: str, acesso: str, cliente: httpx.Client | None = None) -> list[list[str]]:
    """Valores da aba (A:G) com um token de acesso já obtido (conta de serviço ou conector OAuth)."""
    proprio = cliente is None
    cliente = cliente or httpx.Client(timeout=30)
    try:
        r = cliente.get(f"{_SHEETS}/{planilha}/values/{ABA}!A1:G", headers={"Authorization": f"Bearer {acesso}"})
    except httpx.HTTPError as exc:
        raise LeituraFalhou(f"Google fora de alcance ({type(exc).__name__})") from None
    finally:
        if proprio:
            cliente.close()
    if r.status_code != 200:
        raise LeituraFalhou(f"Google recusou a leitura da aba {ABA} ({r.status_code})")
    return r.json().get("values", [])
