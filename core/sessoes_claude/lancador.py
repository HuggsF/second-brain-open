"""Lançador de sessões: o único processo que roda o motor de contêineres e lê o token da assinatura.

Protocolo por socket Unix: uma linha JSON por pedido e uma linha JSON por evento de resposta; a resposta termina
sempre em `{"fim": true}` ou em `{"erro": "<codigo>"}`. Atende um cliente por vez.
"""
from __future__ import annotations

import json
import logging
import os
import socket
from dataclasses import asdict
from pathlib import Path
from typing import Iterator

from core.sessoes_claude.executor_podman import ExecutorPodman
from core.sessoes_claude.servico import SemToken, SessaoInexistente, SessaoOcupada, ServicoSessoes

PROJETOS = ("huggsos",)
FIM = {"fim": True}
_CODIGOS = ((SessaoOcupada, "ocupado"), (SessaoInexistente, "inexistente"), (SemToken, "sem_token"))
_CAMPOS = {"abrir": {"projeto": str, "base": str}, "mensagem": {"sessao": str, "texto": str},
           "interromper": {"sessao": str}, "eventos": {"sessao": str, "desde": int}}

log = logging.getLogger(__name__)


def ler_token(caminho: Path) -> str:
    try:
        token = Path(caminho).read_text(encoding="utf-8").strip()
    except OSError:
        raise SemToken("arquivo do token ausente ou ilegível") from None
    if not token:
        raise SemToken("arquivo do token vazio")
    return token


def montar_servico(db_path: Path, raiz: Path, caminho_token: Path) -> ServicoSessoes:
    """O serviço real: repositório de `HUGGSOS_REPO`, executor Podman e o token lido do arquivo a cada processo."""
    repo = os.environ.get("HUGGSOS_REPO", "").strip()
    if not repo:
        raise RuntimeError("HUGGSOS_REPO não definido")
    return ServicoSessoes(db_path, Path(repo), raiz, ExecutorPodman(), lambda: ler_token(caminho_token))


def _valido(pedido) -> bool:
    campos = _CAMPOS.get(pedido.get("pedido")) if isinstance(pedido, dict) else None
    return campos is not None and all(type(pedido.get(k)) is t for k, t in campos.items())


def atender(servico: ServicoSessoes, pedido: dict) -> Iterator[dict]:
    if not _valido(pedido):
        yield {"erro": "pedido_invalido"}
        return
    try:
        tipo = pedido["pedido"]
        if tipo == "abrir":
            if pedido["projeto"] not in PROJETOS:
                yield {"erro": "projeto_desconhecido"}
                return
            yield {"sessao": servico.abrir(pedido["projeto"], pedido["base"])}
        elif tipo == "mensagem":
            for evento in servico.enviar(pedido["sessao"], pedido["texto"]):
                yield asdict(evento)
        elif tipo == "interromper":
            servico.interromper(pedido["sessao"])
        else:
            yield from servico.eventos(pedido["sessao"], pedido["desde"])
    except tuple(e for e, _ in _CODIGOS) as exc:
        yield {"erro": next(c for e, c in _CODIGOS if isinstance(exc, e))}
        return
    yield FIM


def servir(caminho_socket: Path, servico: ServicoSessoes) -> None:
    caminho = Path(caminho_socket)
    caminho.unlink(missing_ok=True)  # socket de uma execução anterior
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    antiga = os.umask(0o117)  # nasce 0o660, sem janela em que outro usuário conecte
    try:
        srv.bind(str(caminho))
    finally:
        os.umask(antiga)
    os.chmod(caminho, 0o660)
    srv.listen(1)
    with srv:
        while True:
            con, _ = srv.accept()
            with con, con.makefile("rwb") as f:
                try:
                    linha = f.readline()
                    try:
                        pedido = json.loads(linha)
                    except ValueError:
                        pedido = None
                    for resposta in atender(servico, pedido):
                        f.write(json.dumps(resposta, ensure_ascii=False).encode("utf-8") + b"\n")
                        f.flush()
                except Exception as exc:  # cliente que caiu ou falha inesperada não derruba o lançador
                    log.warning("pedido interrompido: %s", type(exc).__name__)
