"""API do painel HuggsOS: estado do vault, notas, busca e revisão de propostas.

Roda num socket Unix (PAINEL_UDS) dentro de uma pasta que só o dono do vault atravessa; quem chega de
fora é o Cloudflare Tunnel, atrás do Cloudflare Access. Os agentes do OpenBot rodam com outro usuário do
sistema e não alcançam este socket, então não aprovam as próprias propostas.
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path
from typing import Any, Dict, Optional

import yaml
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Route

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config import settings
from core import inbox
from core.vault_docs import DocError, resolve_relative

MAX_NOTA = 200_000
WEB_DIR = Path(__file__).resolve().parent.parent / "painel" / "dist"


def sincronizar_indice() -> None:
    """Atualiza o índice de busca depois de mexer no vault. Falha aqui não desfaz a aprovação."""
    try:
        from ingestion.sync import SyncEngine
        SyncEngine().sync_vault(verbose=False)
    except Exception as exc:
        print(f"painel: sync falhou ({type(exc).__name__})", file=sys.stderr)


def _buscar(pergunta: str) -> Dict[str, Any]:
    from core.retriever import BrainRetriever
    return BrainRetriever().query(pergunta, limit=8, include_content=True)


def _trecho(texto: str) -> str:
    """Trecho de busca em texto corrido: sem marcadores de título e de lista do Markdown."""
    limpo = re.sub(r"(?m)^\s*(#{1,6}|[-*]|>)\s+", "", texto or "")
    limpo = re.sub(r"(?:^|\s)#{1,6}\s", " ", limpo)
    return re.sub(r"\s+", " ", limpo).strip()[:400]


def _frente_e_corpo(texto: str) -> tuple[Dict[str, Any], str]:
    if texto.startswith("---"):
        partes = texto.split("---", 2)
        if len(partes) == 3:
            try:
                dados = yaml.safe_load(partes[1])
            except yaml.YAMLError:
                dados = None
            if isinstance(dados, dict):
                return {k: str(v) for k, v in dados.items()}, partes[2].lstrip("\n")
    return {}, texto


def _notas(vault: Path):
    for caminho in vault.rglob("*.md"):
        relativo = caminho.relative_to(vault)
        if relativo.parts[0] in (inbox.PASTA,) or any(p.startswith(".") for p in relativo.parts):
            continue
        yield caminho, relativo


async def estado(request: Request) -> JSONResponse:
    vault = settings.vault_dir
    notas = sum(1 for _ in _notas(vault)) if vault.is_dir() else 0
    return JSONResponse({
        "notas": notas,
        "propostas": len(inbox.listar(vault)),
        "destinos": list(inbox.DESTINOS),
    })


async def propostas(request: Request) -> JSONResponse:
    return JSONResponse({"propostas": inbox.listar(settings.vault_dir)})


async def nota(request: Request) -> JSONResponse:
    caminho = request.query_params.get("caminho", "")
    try:
        arquivo = resolve_relative(settings.vault_dir, caminho)
    except DocError:
        arquivo = None
    if arquivo is None or arquivo.suffix != ".md":
        return JSONResponse({"erro": "nota não encontrada"}, status_code=404)
    frente, corpo = _frente_e_corpo(arquivo.read_text(encoding="utf-8")[:MAX_NOTA])
    return JSONResponse({"caminho": arquivo.relative_to(settings.vault_dir).as_posix(),
                         "frente": frente, "corpo": corpo})


async def recentes(request: Request) -> JSONResponse:
    vault = settings.vault_dir
    itens = []
    if vault.is_dir():
        for caminho, relativo in _notas(vault):
            frente, corpo = _frente_e_corpo(caminho.read_text(encoding="utf-8")[:4000])
            titulo = next((l[2:].strip() for l in corpo.splitlines() if l.startswith("# ")), caminho.stem)
            itens.append({"caminho": relativo.as_posix(), "titulo": titulo,
                          "tipo": frente.get("type", relativo.parts[0] if len(relativo.parts) > 1 else ""),
                          "data": frente.get("date", ""), "mtime": caminho.stat().st_mtime})
    itens.sort(key=lambda i: i["mtime"], reverse=True)
    return JSONResponse({"notas": itens[:30]})


async def busca(request: Request) -> JSONResponse:
    pergunta = (request.query_params.get("q") or "").strip()
    if not pergunta or len(pergunta) > 300:
        return JSONResponse({"erro": "pergunta vazia ou longa demais"}, status_code=400)
    resultado = _buscar(pergunta)
    fontes = [{
        "caminho": f.get("file_path") or "",
        "titulo": f.get("doc_title") or "",
        "trecho": _trecho(f.get("content") or ""),
        "score": round(float(f.get("score") or 0), 3),
    } for f in resultado.get("sources") or []]
    return JSONResponse({"pergunta": pergunta, "fontes": fontes, "avisos": resultado.get("gaps") or []})


async def _json(request: Request) -> Optional[Dict[str, Any]]:
    if request.headers.get("content-type", "").split(";")[0].strip() != "application/json":
        return None
    try:
        corpo = await request.json()
    except ValueError:
        return {}
    return corpo if isinstance(corpo, dict) else {}


async def aprovar(request: Request) -> JSONResponse:
    corpo = await _json(request)
    if corpo is None:
        return JSONResponse({"erro": "envie JSON"}, status_code=415)
    try:
        destino = inbox.aprovar(settings.vault_dir, corpo.get("caminho"), corpo.get("destino"))
    except inbox.PropostaRecusada as exc:
        return JSONResponse({"erro": str(exc)}, status_code=400)
    sincronizar_indice()
    return JSONResponse({"caminho": destino.relative_to(settings.vault_dir).as_posix()})


async def recusar(request: Request) -> JSONResponse:
    corpo = await _json(request)
    if corpo is None:
        return JSONResponse({"erro": "envie JSON"}, status_code=415)
    try:
        destino = inbox.recusar(settings.vault_dir, corpo.get("caminho"))
    except inbox.PropostaRecusada as exc:
        return JSONResponse({"erro": str(exc)}, status_code=400)
    return JSONResponse({"caminho": destino.relative_to(settings.vault_dir).as_posix()})


class _Cabecalhos(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        resposta = await call_next(request)
        resposta.headers["X-Frame-Options"] = "DENY"
        resposta.headers["X-Content-Type-Options"] = "nosniff"
        resposta.headers["Referrer-Policy"] = "no-referrer"
        if request.url.path.startswith("/api/"):
            resposta.headers["Cache-Control"] = "no-store"
        return resposta


def criar_app(web_dir: Path = WEB_DIR) -> Starlette:
    web_dir = Path(web_dir)

    async def front(request: Request) -> Response:
        caminho = request.path_params.get("caminho", "")
        if caminho:
            try:
                arquivo = resolve_relative(web_dir, caminho)
            except DocError:
                arquivo = None
            if arquivo is not None:
                return FileResponse(arquivo)
        indice = web_dir / "index.html"
        if not indice.is_file():
            return JSONResponse({"erro": "front não compilado"}, status_code=503)
        return FileResponse(indice)

    rotas = [
        Route("/api/estado", estado),
        Route("/api/propostas", propostas),
        Route("/api/propostas/aprovar", aprovar, methods=["POST"]),
        Route("/api/propostas/recusar", recusar, methods=["POST"]),
        Route("/api/nota", nota),
        Route("/api/recentes", recentes),
        Route("/api/busca", busca),
        Route("/", front),
        Route("/{caminho:path}", front),
    ]
    return Starlette(routes=rotas, middleware=[Middleware(_Cabecalhos)])


app = criar_app()


if __name__ == "__main__":
    import uvicorn
    soquete = os.environ.get("PAINEL_UDS")
    if not soquete:
        raise SystemExit("defina PAINEL_UDS com o caminho do socket Unix")
    uvicorn.run(app, uds=soquete, proxy_headers=False, server_header=False)
