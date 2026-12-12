"""API do painel HuggsOS: estado do vault, notas, busca e revisão de propostas.

Roda num socket Unix (PAINEL_UDS) dentro de uma pasta que só o dono do vault atravessa; quem chega de
fora é o Cloudflare Tunnel, atrás do Cloudflare Access. Os agentes do OpenBot rodam com outro usuário do
sistema e não alcançam este socket, então não aprovam as próprias propostas.
"""
from __future__ import annotations

import functools
import json
from urllib.parse import quote
import os
import re
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

import yaml
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.middleware import Middleware
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Route

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config import settings
from core import acesso
from core import ficha as ficha_core
from core import artefatos as artefatos_core
from core import fornecedores
from core import inbox, metadados
from core.demand_lifecycle import (_BLOCKABLE_PHASES, _VALID_TRANSITIONS, Demand, _gate, DemandLifecycleService,
                                   DemandNotFoundError, InvalidTransitionError, MissingArtefactError, Phase)
from core.docs_registry import DocsRegistryError
from core.budget import restante_do_papel
from core.confirmacoes import CodigoInvalido, CodigoVencido, Confirmacoes, versao
from core import briefing
from core.nucleo import motor
from core.nucleo.execucoes import Estado, Execucoes, TransicaoInvalida
from core.eventos import Eventos
from core.triagem import PROXIMA_FASE, Trilha, aprovar_triagem
from core.vault_docs import PREFIXO_FICHAS, DocError, fichas_fora, resolve_relative

MAX_NOTA = 200_000
WEB_DIR = Path(__file__).resolve().parent.parent / "painel" / "dist"


def exige(*papeis: acesso.Papel):
    """Decorador de rota: quem não tem um dos papéis recebe 403, antes de a rota ler qualquer coisa."""
    def decorar(rota):
        @functools.wraps(rota)
        async def envolta(request):
            if request.state.identidade.papel not in papeis:
                return JSONResponse({"erro": "sem acesso"}, status_code=403)
            return await rota(request)
        envolta.papeis = papeis  # lido pelo inventário de rotas nos testes
        return envolta
    return decorar


so_mantenedor = exige("mantenedor")

# Rotas /api abertas aos dois papéis (cada uma filtra o que mostra); toda outra rota /api usa @so_mantenedor.
ROTAS_DOS_DOIS_PAPEIS = {"/api/eu", "/api/projetos", "/api/projetos/{slug}", "/api/demandas", "/api/demandas/{id}",
                         "/api/demandas/{id}/fase", "/api/demandas/{id}/bloquear", "/api/demandas/{id}/desbloquear",
                         "/api/demandas/{id}/cancelar", "/api/artefatos", "/api/artefatos/{sha}", "/api/chamados", "/api/chamados/{id}",
                         "/api/chamados/{id}/estado", "/api/chamados/{id}/comentario",
                         "/api/chamados/{id}/ingerir", "/api/fornecedores", "/api/pendencias", "/api/chat", "/api",
                         "/api/{resto:path}"}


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


@so_mantenedor
async def estado(request: Request) -> JSONResponse:
    vault = settings.vault_dir
    notas = sum(1 for _ in _notas(vault)) if vault.is_dir() else 0
    return JSONResponse({
        "notas": notas,
        "propostas": len(inbox.listar(vault)),
        "destinos": list(inbox.DESTINOS),
    })


@so_mantenedor
async def propostas(request: Request) -> JSONResponse:
    return JSONResponse({"propostas": inbox.listar(settings.vault_dir)})


@so_mantenedor
async def nota(request: Request) -> JSONResponse:
    caminho = request.query_params.get("caminho", "")
    try:
        arquivo = resolve_relative(settings.vault_dir, caminho)
    except DocError:
        arquivo = None
    if arquivo is None or arquivo.suffix != ".md":
        return JSONResponse({"erro": "nota não encontrada"}, status_code=404)
    frente, corpo = _frente_e_corpo(arquivo.read_text(encoding="utf-8")[:MAX_NOTA])
    rel = arquivo.relative_to(settings.vault_dir).as_posix()
    return JSONResponse({"caminho": rel, "frente": frente, "corpo": corpo,
                         "meta": metadados.ler(settings.demands_db, "nota", rel)})


@so_mantenedor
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


@so_mantenedor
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


def ator(request: Request) -> str:
    """Quem agiu vem da identidade validada na borda, nunca do corpo do pedido."""
    i = request.state.identidade
    return f"painel:{i.papel}:{i.email}"


async def _json(request: Request) -> Optional[Dict[str, Any]]:
    if request.headers.get("content-type", "").split(";")[0].strip() != "application/json":
        return None
    try:
        corpo = await request.json()
    except ValueError:
        return {}
    return corpo if isinstance(corpo, dict) else {}


@so_mantenedor
async def aprovar(request: Request) -> JSONResponse:
    corpo = await _json(request)
    if corpo is None:
        return JSONResponse({"erro": "envie JSON"}, status_code=415)
    try:
        destino = inbox.aprovar(settings.vault_dir, corpo.get("caminho"), corpo.get("destino"), ator(request))
    except inbox.PropostaRecusada as exc:
        return JSONResponse({"erro": str(exc)}, status_code=400)
    sincronizar_indice()
    return JSONResponse({"caminho": destino.relative_to(settings.vault_dir).as_posix()})


@so_mantenedor
async def recusar(request: Request) -> JSONResponse:
    corpo = await _json(request)
    if corpo is None:
        return JSONResponse({"erro": "envie JSON"}, status_code=415)
    try:
        destino = inbox.recusar(settings.vault_dir, corpo.get("caminho"), ator(request))
    except inbox.PropostaRecusada as exc:
        return JSONResponse({"erro": str(exc)}, status_code=400)
    return JSONResponse({"caminho": destino.relative_to(settings.vault_dir).as_posix()})


# ── Projetos (fichas) e quadro de demandas ─────────────────────────

_SLUG = re.compile(r"^[a-z0-9][a-z0-9-]*$")
_ACOES = {Phase.BLOCKED, Phase.CANCELLED}  # têm rota própria, fora dos botões de fase
MAX_SECAO = 60_000


class _Recusa(ValueError):
    """Pedido malformado (400)."""


def _produtos() -> Optional[list]:
    from core.geracao import ligacao
    from core.produtos import ler_produtos
    return list(ler_produtos(ligacao.caminho_produtos())) or None


def _servico() -> DemandLifecycleService:
    """Serviço com o mesmo catálogo de produtos do `cli.py`, para os portões valerem igual."""
    svc = DemandLifecycleService(settings.demands_db)
    svc.set_produtos(_produtos())
    return svc


def _projeto_da_demanda(d: Demand) -> Optional[str]:
    """A ficha da demanda: o produto da triagem e, antes dela, `classification.projeto` (ADR-009)."""
    triagem = (d.artefacts or {}).get("triagem")
    if isinstance(triagem, dict) and isinstance(triagem.get("produto"), str) and triagem["produto"].strip():
        return triagem["produto"].strip()
    projeto = (d.classification or {}).get("projeto")
    return projeto if isinstance(projeto, str) and projeto else None


_COM_VOCE = {"intake": "triar", "review": "revisar", "blocked": "desbloquear"}


def atuacao(fase: str, aberta: Optional[tuple], espera: Optional[tuple]) -> Optional[Dict[str, str]]:
    """Quem está com a demanda e o que faz. `aberta` = (tipo, estado, atualizada) da execução aberta;
    `espera` = (motivo, quando) do orquestrador. Feita ou cancelada: None."""
    if fase in _COM_VOCE:
        return {"quem": "você", "faz": _COM_VOCE[fase], "desde": ""}
    if fase not in ("spike", "spec", "dev"):
        return None
    if aberta:
        tipo, estado, desde = aberta
        faz = "esperando sua aprovação" if estado == "aguardando_aprovacao" else "trabalhando"
        return {"quem": "Esteira" if tipo == "fase" else "executor", "faz": faz, "desde": desde}
    if fase == "dev":
        return {"quem": "ninguém", "faz": "espera executor", "desde": ""}
    if espera:
        return {"quem": "ninguém", "faz": espera[0], "desde": espera[1]}
    return {"quem": "Esteira", "faz": "na fila", "desde": ""}


def _atuacoes() -> tuple[dict, dict]:
    """(demanda -> execução aberta mais recente, demanda -> espera) numa leitura só."""
    from core.nucleo import banco
    db = settings.demands_db
    banco.preparar(db)
    c = banco.conectar(db)
    try:
        abertas = {d: (t, e, a) for d, t, e, a in c.execute(
            "SELECT demanda, tipo, estado, atualizada FROM execucoes WHERE demanda != '' AND estado IN (?, ?, ?)"
            " ORDER BY id", (*ESTADOS_ATIVOS, Estado.AGUARDANDO_APROVACAO.value))}
        espera = {d: (m, q) for d, m, q in c.execute("SELECT demanda, motivo, quando FROM orquestrador_espera")}
    finally:
        c.close()
    return abertas, espera


def _cartao(d: Demand, metas: Optional[Dict[str, Any]] = None, atuacoes: Optional[tuple] = None) -> Dict[str, Any]:
    """`metas` (id -> meta, de uma leitura só) evita uma conexão por cartão nas listas."""
    bloqueada = d.phase == Phase.BLOCKED
    abertas, espera = atuacoes if atuacoes is not None else _atuacoes()
    return {"atuacao": atuacao(d.phase.value, abertas.get(d.id), espera.get(d.id)),
            "id": d.id, "titulo": d.title, "fase": d.phase.value, "dias": d.days_in_current_phase,
            "selo": d.phase_age_badge, "bloqueada": bloqueada,
            "aguardando": (d.blocked_metadata or {}).get("waiting_on", "") if bloqueada else "",
            "projeto": _projeto_da_demanda(d), "prioridade": d.priority,
            "meta": (metas.get(d.id) if metas is not None
                     else metadados.ler(settings.demands_db, "demanda", d.id))}


NOMES_ARTEFATO = {
    "triagem": "triagem aprovada", "visao": "visão aprovada", "cronograma": "cronograma",
    "historias": "histórias de usuário", "telas": "desenho das telas", "casos_de_uso": "casos de uso",
    "rnf": "requisitos não funcionais", "regras": "regras aprovadas", "teste_reproducao": "teste que reproduz o bug",
    "evidence": "evidência de que funciona", "aceite_area": "aceite da área", "rastreio": "rastreio entre regras e testes",
}


def _legivel(itens) -> list:
    from cli import _pendencia_legivel
    return [NOMES_ARTEFATO.get(str(i)) or _pendencia_legivel(str(i)) for i in itens]


def _triagem(d: Demand) -> Dict[str, str]:
    triagem = (d.artefacts or {}).get("triagem")
    if not isinstance(triagem, dict) or not triagem:
        return {"estado": "ausente", "trilha": "", "aprovada_por": ""}
    por = str(triagem.get("aprovada_por") or "").strip()
    return {"estado": "aprovada" if por else "pendente", "trilha": str(triagem.get("trilha") or ""),
            "aprovada_por": por}


def _caminho(svc: DemandLifecycleService, d: Demand) -> list:
    """Cada passagem do fluxo com o que o portão exige e o que ainda falta; a trilha da triagem define o exigido."""
    sequencia = list(PROXIMA_FASE.items())
    fase = d.phase.value
    if d.phase == Phase.BLOCKED:
        fase = (d.blocked_metadata or {}).get("origin_phase") or fase
    ordem = [o for o, _ in sequencia] + ["done"]
    atual = ordem.index(fase) if fase in ordem else None  # cancelada não tem passagem atual
    triada = _triagem(d)["estado"] == "aprovada"
    passos = []
    for i, (de, para) in enumerate(sequencia):
        exige, falta, _ = _gate(Phase(de), Phase(para), d.artefacts or {}, svc._produtos)
        estado = "adiante" if atual is None or i > atual else ("atual" if i == atual else "passou")
        sem_trilha = not triada and de != "intake"
        passos.append({"de": de, "para": para, "estado": estado,
                       "exige": None if sem_trilha else _legivel(exige),
                       "falta": [] if sem_trilha or estado == "passou" else _legivel(falta)})
    return passos


def _todas_demandas() -> list:
    # shortcut: lê até 2000 demandas de uma vez; paginar se o banco passar disso
    return _servico().list_demands(limit=2000)


def _fichas() -> list:
    raiz = Path(settings.fichas_dir)
    if not raiz.is_dir():
        return []
    return sorted(p for p in raiz.iterdir() if p.is_dir() and _SLUG.match(p.name) and (p / "ficha.md").is_file())


def _pasta_da_ficha(slug: str) -> Optional[Path]:
    """Pasta da ficha dentro de `fichas_dir`; qualquer outra coisa (`..`, `_modelos`, link para fora) é None."""
    if not _SLUG.match(slug or ""):
        return None
    raiz = Path(settings.fichas_dir).resolve()
    pasta = (raiz / slug).resolve()
    if pasta.parent != raiz or not (pasta / "ficha.md").is_file():
        return None
    return pasta


def _ficha_dados(slug: Optional[str]) -> Optional[dict]:
    pasta = _pasta_da_ficha(slug or "")
    return _campos(pasta / "ficha.md")[0] if pasta else None


def _ve(request: Request, d: Optional[Demand]) -> bool:
    """Demanda existe e o papel vê o projeto dela; quem não vê recebe o mesmo 404 de inexistente."""
    if d is None:
        return False
    projeto = _projeto_da_demanda(d)
    return acesso.ve_demanda(request.state.identidade, projeto, _ficha_dados(projeto))


def _campos(arquivo: Path) -> tuple:
    dados, corpo, _ = ficha_core._ler(arquivo)
    return (dados or {}), corpo[:MAX_SECAO]


def _texto(valor: Any) -> str:
    return "" if valor is None else str(valor)


def _auditorias_da(pasta: Path) -> list:
    itens = []
    for arquivo in sorted((pasta / ficha_core.ARQUIVOS[6]).glob("*.md")):
        if arquivo.name == "_secao.md":
            continue
        dados, corpo = _campos(arquivo)
        itens.append({"arquivo": arquivo.name, "data": _texto(dados.get("data")), "etapa": _texto(dados.get("etapa")),
                      "veredito": _texto(dados.get("veredito")), "criterio": _texto(dados.get("criterio")),
                      "pendencia": _texto(dados.get("pendencia")), "texto": corpo})
    itens.sort(key=lambda a: (a["data"], a["arquivo"]), reverse=True)
    return itens


def _problemas(resultado) -> list:
    return resultado.problemas + [p for s in resultado.secoes for p in s.problemas]


async def projetos(request: Request) -> JSONResponse:
    demandas_ = _todas_demandas()
    itens = []
    for pasta in _fichas():
        dados, _ = _campos(pasta / "ficha.md")
        if not acesso.ve_projeto(request.state.identidade, dados):
            continue
        resultado = ficha_core.validar(pasta, settings.base_dir)
        auditorias = _auditorias_da(pasta)
        fases = {f.value: 0 for f in Phase}
        for d in demandas_:
            if _projeto_da_demanda(d) == pasta.name:
                fases[d.phase.value] += 1
        itens.append({"slug": pasta.name, "nome": _texto(dados.get("nome")) or pasta.name,
                      "porte": _texto(dados.get("porte")), "estado": _texto(dados.get("estado")),
                      "situacao": resultado.situacao, "problemas": len(_problemas(resultado)),
                      "ultima_auditoria": auditorias[0]["data"] if auditorias else "", "fases": fases})
    return JSONResponse({"projetos": itens})


async def projeto(request: Request) -> JSONResponse:
    pasta = _pasta_da_ficha(request.path_params["slug"])
    dados, resumo = _campos(pasta / "ficha.md") if pasta else ({}, "")
    if pasta is None or not acesso.ve_projeto(request.state.identidade, dados):
        return JSONResponse({"erro": "ficha não encontrada"}, status_code=404)
    resultado = ficha_core.validar(pasta, settings.base_dir)
    secoes = []
    for s in resultado.secoes:
        arquivo = pasta / ficha_core.ARQUIVOS[s.numero]
        texto = _campos(arquivo)[1] if s.numero != 0 and arquivo.is_file() else ""
        secoes.append({"numero": s.numero, "arquivo": ficha_core.ARQUIVOS[s.numero], "presente": arquivo.exists(),
                       "situacao": s.situacao, "problemas": s.problemas, "texto": texto})
    adrs = []
    for arquivo in sorted((pasta / ficha_core.ARQUIVOS[4]).glob("ADR-*.md")):
        campos, corpo = _campos(arquivo)
        titulo = next((l[2:].strip() for l in corpo.splitlines() if l.startswith("# ")), arquivo.stem)
        adrs.append({"id": _texto(campos.get("id")) or arquivo.stem, "titulo": titulo,
                     "status": _texto(campos.get("status")), "data": _texto(campos.get("data")),
                     "arquivo": arquivo.name, "texto": corpo})
    return JSONResponse({"slug": pasta.name, "nome": _texto(dados.get("nome")) or pasta.name,
                         "porte": _texto(dados.get("porte")), "estado": _texto(dados.get("estado")),
                         "situacao": resultado.situacao, "resumo": resumo, "secoes": secoes, "adrs": adrs,
                         "auditorias": _auditorias_da(pasta), "problemas": _problemas(resultado)})


async def demandas(request: Request) -> JSONResponse:
    filtro = request.query_params.get("projeto") or None
    fase = request.query_params.get("fase") or None
    if fase is not None and fase not in {f.value for f in Phase}:
        return JSONResponse({"erro": f"fase desconhecida: {fase}"}, status_code=400)
    fases: Dict[str, list] = {f.value: [] for f in Phase}
    fichas_vistas: Dict[Optional[str], bool] = {}
    todas = _todas_demandas()
    metas = metadados.ler_varios(settings.demands_db, "demanda", [d.id for d in todas])
    atuacoes = _atuacoes()
    for d in todas:
        if (filtro and _projeto_da_demanda(d) != filtro) or (fase and d.phase.value != fase):
            continue
        projeto = _projeto_da_demanda(d)
        if projeto not in fichas_vistas:
            fichas_vistas[projeto] = acesso.ve_demanda(request.state.identidade, projeto, _ficha_dados(projeto))
        if not fichas_vistas[projeto]:
            continue
        fases[d.phase.value].append(_cartao(d, metas, atuacoes))
    return JSONResponse({"fases": fases})


def _detalhe(svc: DemandLifecycleService, d: Demand) -> Dict[str, Any]:
    try:
        pendencias = _legivel(svc.pendencias(d.id))
    except DocsRegistryError as exc:
        pendencias = [str(exc)]
    # bloqueada sai pelo desbloquear, que volta à fase de origem
    destinos = [] if d.phase == Phase.BLOCKED else [
        f.value for f in Phase if f in _VALID_TRANSITIONS.get(d.phase, set()) and f not in _ACOES]
    return {**_cartao(d), "descricao": d.description, "pendencias": pendencias, "destinos": destinos,
            "pode_bloquear": d.phase in _BLOCKABLE_PHASES, "pode_desbloquear": d.phase == Phase.BLOCKED,
            "pode_cancelar": d.phase not in (Phase.DONE, Phase.CANCELLED),
            "triagem": _triagem(d), "caminho": _caminho(svc, d),
            "bloqueio": d.blocked_metadata, "cancelamento": d.cancel_metadata,
            "historico": (d.agent_history or [])[-20:]}


async def demanda(request: Request) -> JSONResponse:
    svc = _servico()
    d = svc.get_demand(request.path_params["id"].strip().upper())
    if not _ve(request, d):
        return JSONResponse({"erro": "demanda não encontrada"}, status_code=404)
    return JSONResponse(_detalhe(svc, d))


def _motivo(corpo: Dict[str, Any], obrigatorio: bool = True) -> str:
    motivo = corpo.get("motivo")
    motivo = motivo.strip() if isinstance(motivo, str) else ""
    if obrigatorio and not motivo:
        raise _Recusa("diga o motivo")
    return motivo[:2000]


async def _acao_de_demanda(request: Request, executar) -> JSONResponse:
    """Roda `executar(svc, id, corpo, ator)` e traduz os erros do serviço; os portões ficam no serviço."""
    corpo = await _json(request)
    if corpo is None:
        return JSONResponse({"erro": "envie JSON"}, status_code=415)
    svc = _servico()
    did = request.path_params["id"].strip().upper()
    if not _ve(request, svc.get_demand(did)):
        return JSONResponse({"erro": "demanda não encontrada"}, status_code=404)
    try:
        executar(svc, did, corpo, ator(request))
    except _Recusa as exc:
        return JSONResponse({"erro": str(exc)}, status_code=400)
    except DemandNotFoundError:
        return JSONResponse({"erro": "demanda não encontrada"}, status_code=404)
    except InvalidTransitionError as exc:
        return JSONResponse({"erro": f"mudança não permitida: {exc}"}, status_code=409)
    except MissingArtefactError as exc:
        return JSONResponse({"erro": "o portão desta mudança pede o que ainda falta",
                             "faltando": _legivel(exc.missing), "detalhe": exc.detail}, status_code=422)
    except DocsRegistryError as exc:
        return JSONResponse({"erro": str(exc), "faltando": []}, status_code=422)
    return JSONResponse(_detalhe(svc, svc.get_demand(did)))


async def mudar_fase(request: Request) -> JSONResponse:
    def executar(svc, did, corpo, quem):
        try:
            alvo = Phase(corpo.get("fase"))
        except ValueError:
            raise _Recusa(f"fase desconhecida: {corpo.get('fase')}")
        motivo = _motivo(corpo, obrigatorio=False)
        svc.transition(did, alvo, actor=quem, reason=motivo, rework_reason=motivo)
    return await _acao_de_demanda(request, executar)


async def bloquear(request: Request) -> JSONResponse:
    def executar(svc, did, corpo, quem):
        motivo = _motivo(corpo)
        svc.block_demand(did, waiting_on=motivo, actor=quem, reason=motivo)
    return await _acao_de_demanda(request, executar)


async def desbloquear(request: Request) -> JSONResponse:
    return await _acao_de_demanda(request, lambda svc, did, corpo, quem: svc.unblock_demand(
        did, actor=quem, reason=_motivo(corpo)))


async def cancelar(request: Request) -> JSONResponse:
    return await _acao_de_demanda(request, lambda svc, did, corpo, quem: svc.cancel_demand(
        did, reason=_motivo(corpo), actor=quem))


# -- confirmação pelo link (ADR-006 da ficha assistente-pessoal) ---------------------------------------

VENCIDO = "Este link já foi usado ou venceu."


def _agora() -> datetime:
    return datetime.now(timezone.utc)


def _abrir_confirmacao(codigo: str):
    """(confirmação, serviço, demanda, triagem) ou a resposta de recusa; a triagem tem de ser a do aviso."""
    conf_db = Confirmacoes(settings.demands_db)
    try:
        conf = conf_db.abrir(codigo, _agora())
    except CodigoInvalido:
        return JSONResponse({"erro": "link desconhecido"}, status_code=404)
    except CodigoVencido:
        return JSONResponse({"erro": VENCIDO}, status_code=410)
    if conf.tipo == "briefing":
        return conf_db, conf, None, None, None
    if conf.tipo == "acao":
        if conf.execucao_id is not None:
            try:
                parada = Execucoes(settings.demands_db).ler(conf.execucao_id).estado == Estado.AGUARDANDO_APROVACAO
            except KeyError:
                parada = False
            if not parada:
                return JSONResponse({"erro": "esta ação já foi resolvida por outro caminho"}, status_code=410)
        return conf_db, conf, None, None, None
    svc = _servico()
    d = svc.get_demand(conf.demanda)
    triagem = (d.artefacts or {}).get("triagem") if d else None
    if d is None or d.phase != Phase.INTAKE or (
            isinstance(triagem, dict) and str(triagem.get("aprovada_por") or "").strip()):
        return JSONResponse({"erro": "esta triagem já foi resolvida por outro caminho"}, status_code=410)
    if not isinstance(triagem, dict) or versao(triagem) != conf.versao:
        return JSONResponse({"erro": "a triagem mudou depois do aviso; espere o link novo"}, status_code=409)
    return conf_db, conf, svc, d, triagem


@so_mantenedor
async def confirmacao(request: Request) -> JSONResponse:
    aberta = _abrir_confirmacao(request.path_params["codigo"])
    if isinstance(aberta, JSONResponse):
        return aberta
    _, conf, svc, d, triagem = aberta
    if conf.tipo == "briefing":
        return JSONResponse({"tipo": "briefing", "descricao": conf.descricao, "expira": conf.expira,
                             "itens": briefing.itens_avaliaveis(settings.demands_db, conf.id)})
    if conf.tipo == "acao":
        pendente = None
        if conf.execucao_id is not None:  # o que será feito, inteiro, para o ok cobrir tudo o que sai
            historico = Execucoes(settings.demands_db).ler(conf.execucao_id).checkpoint.get("historico") or []
            if historico and "observacao" not in historico[-1]:
                pendente = {"ferramenta": historico[-1].get("ferramenta"), "argumentos": historico[-1].get("argumentos")}
        return JSONResponse({"tipo": "acao", "descricao": conf.descricao, "demanda": conf.demanda,
                             "execucao_id": conf.execucao_id, "custo": conf.custo_reservado, "expira": conf.expira,
                             "pendente": pendente})
    return JSONResponse({"tipo": conf.tipo, "demanda": _cartao(d), "triagem": triagem,
                         "caminho": _caminho(svc, d), "expira": conf.expira})


@so_mantenedor
async def responder_confirmacao(request: Request) -> JSONResponse:
    corpo = await _json(request)
    if corpo is None:
        return JSONResponse({"erro": "envie JSON"}, status_code=415)
    codigo = request.path_params["codigo"]
    aberta = _abrir_confirmacao(codigo)
    if isinstance(aberta, JSONResponse):
        return aberta
    conf_db, conf, svc, d, triagem = aberta
    resposta = corpo.get("resposta")
    quem = ator(request)
    if conf.tipo == "briefing":
        notas = corpo.get("notas")
        if not isinstance(notas, dict):
            return JSONResponse({"erro": "envie a nota de cada item"}, status_code=400)
        try:
            n = briefing.avaliar(settings.demands_db, codigo, notas, _agora())
        except CodigoVencido:
            return JSONResponse({"erro": VENCIDO}, status_code=410)
        except ValueError as exc:
            return JSONResponse({"erro": str(exc)}, status_code=400)
        return JSONResponse({"resposta": "avaliada", "avaliados": n})
    if conf.tipo == "acao":
        return _responder_acao(conf_db, conf, codigo, resposta, corpo, quem)
    eventos = Eventos(settings.demands_db)
    try:
        if resposta == "devolvida":
            conf_db.responder(codigo, "devolvida", _motivo(corpo), _agora())
            eventos.registrar(d.id, "confirmacao.respondida", quem,
                              {"tipo_confirmacao": conf.tipo, "resposta": "devolvida"})
            return JSONResponse({"resposta": "devolvida", "demanda": _cartao(d)})
        if resposta != "aprovada":
            raise _Recusa("resposta deve ser aprovada ou devolvida")
        escolhida = str(triagem.get("trilha") or "")
        trilha = str(corpo.get("trilha") or escolhida or triagem.get("trilha_sugerida") or "")
        if trilha not in {t.value for t in Trilha}:
            raise _Recusa("escolha a trilha")
        if escolhida and trilha != escolhida:
            raise _Recusa(f"a trilha {escolhida} já foi escolhida; troque com 'cli.py demanda trilha'")
        aprovada, erros = aprovar_triagem(triagem, trilha, request.state.identidade.papel, _agora(), _produtos())
        if erros:
            return JSONResponse({"erro": "a triagem ainda não vale", "faltando": erros}, status_code=422)
        conf_db.responder(codigo, "aprovada", "", _agora())
    except _Recusa as exc:
        return JSONResponse({"erro": str(exc)}, status_code=400)
    except CodigoVencido:
        return JSONResponse({"erro": VENCIDO}, status_code=410)
    # código já gasto: confere de novo a triagem e, se a gravação não acontecer, devolve o link
    try:
        atual = (svc.get_demand(d.id).artefacts or {}).get("triagem")
        if versao(atual) != conf.versao:
            conf_db.reabrir(codigo)
            return JSONResponse({"erro": "a triagem mudou depois do aviso; espere o link novo"}, status_code=409)
        svc.update_artefact(d.id, "triagem", aprovada)
    except Exception:
        conf_db.reabrir(codigo)
        raise
    eventos.registrar(d.id, "confirmacao.respondida", quem, {"tipo_confirmacao": conf.tipo, "resposta": "aprovada"})
    aviso = None
    if d.phase == Phase.INTAKE:
        try:
            svc.transition(d.id, Phase.SPIKE, actor=quem, reason="triagem aprovada pelo link")  # grava fase.mudou
        except (InvalidTransitionError, MissingArtefactError, DocsRegistryError) as exc:
            # a aprovação vale; a mudança de fase fica para o quadro, com o que falta à vista
            aviso = f"triagem aprovada, mas a demanda ficou em Entrada: {exc}"
    return JSONResponse({"resposta": "aprovada", "demanda": _detalhe(svc, svc.get_demand(d.id)), "aviso": aviso})


def _responder_acao(conf_db, conf, codigo: str, resposta, corpo, quem: str) -> JSONResponse:
    """Ok (ou não) para uma ação; com execução, a resposta religa ou encerra a execução parada."""
    if resposta not in ("aprovada", "recusada"):
        return JSONResponse({"erro": "resposta deve ser aprovada ou recusada"}, status_code=400)
    estado = None
    try:
        if conf.execucao_id is None:
            conf_db.responder(codigo, resposta, _motivo(corpo, False), _agora())
        else:  # resposta e mudança da execução numa transação só
            estado = motor.responder(settings.demands_db, conf.execucao_id, resposta, quem, _agora(),
                                     codigo=codigo, motivo=_motivo(corpo, False)).estado.value
    except CodigoVencido:
        return JSONResponse({"erro": VENCIDO}, status_code=410)
    except TransicaoInvalida:
        return JSONResponse({"erro": "esta ação já foi resolvida por outro caminho"}, status_code=410)
    if conf.demanda:
        Eventos(settings.demands_db).registrar(conf.demanda, "confirmacao.respondida", quem,
                                               {"tipo_confirmacao": "acao", "resposta": resposta})
    return JSONResponse({"resposta": resposta, "descricao": conf.descricao, "execucao": estado})


# -- execuções do agente (Fase 5) ----------------------------------------------------------------------------

def _execucao_json(ex, criada: str, atualizada: str, metas: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    cp = ex.checkpoint
    historico = [{k: v for k, v in h.items() if k in ("volta", "pensamento", "acao", "ferramenta", "argumentos",
                                                       "observacao", "resposta")} for h in cp.get("historico", [])]
    return {"id": ex.id, "tipo": ex.tipo, "demanda": ex.demanda, "estado": ex.estado.value, "motivo": ex.motivo,
            "objetivo": str(cp.get("objetivo") or ""), "historico": historico, "criada": criada,
            "parado": (cp.get("_parado") or {}).get("passo") if ex.estado.value == "aguardando_aprovacao" else None,
            "atualizada": atualizada, "meta": (metas.get(str(ex.id)) if metas is not None
                                       else metadados.ler(settings.demands_db, "execucao", str(ex.id)))}


@so_mantenedor
async def execucoes(request: Request) -> JSONResponse:
    lista = Execucoes(settings.demands_db).listar(50)
    metas = metadados.ler_varios(settings.demands_db, "execucao", [str(item[0].id) for item in lista])
    return JSONResponse({"execucoes": [_execucao_json(*item, metas) for item in lista]})


def _orcamento():
    """O acompanhante de gasto do perfil ativo (mesmo banco do CLI); None sem bloco `budget`."""
    from core.budget import BudgetTracker
    from core.local_tasks.profile import load_profile
    cfg = load_profile().budget
    return BudgetTracker(settings.base_dir / ".runtime" / "budget.db", cfg) if cfg else None


def _num(v: float) -> float:
    return round(float(v), 6)


@so_mantenedor
async def custo(request: Request) -> JSONResponse:
    from core.agente.servico import gasto_agrupado
    t = _orcamento()
    if t is None:
        return JSONResponse({"erro": "perfil sem orçamento"}, status_code=404)
    try:
        st, cfg, agora = t.status(), t.config, _agora()
        hoje = agora.strftime("%Y-%m-%dT00:00:00")
        return JSONResponse({
            "estado": st.state,
            "dia": {"gasto": _num(st.daily_spent), "limite": st.daily_limit, "restante": _num(st.daily_remaining)},
            "mes": {"gasto": _num(st.monthly_spent), "limite": st.monthly_limit, "restante": _num(st.monthly_remaining)},
            "por_demanda": [{"demanda": d, "gasto": _num(g), "teto": cfg.por_demanda_usd}
                            for d, g in gasto_agrupado(settings.demands_db, "demanda").items()],
            "por_agente": [{"agente": a, "gasto": _num(g), "teto": cfg.por_agente_dia_usd}
                           for a, g in gasto_agrupado(settings.demands_db, "tipo", hoje).items()],
            "historico": [{"dia": h["date"], "gasto": _num(h["actual_usd"])} for h in t.history(30)],
        })
    finally:
        t.close()

MAX_PERGUNTA = 4000
_trava_chat = threading.Lock()


def _retriever():
    return None  # `conversa.responder` usa o BrainRetriever padrão; os testes trocam por um com gerador falso


def _db_orcamento() -> Path:
    return settings.base_dir / ".runtime" / "budget.db"


def _pastas_visiveis(ident: acesso.Identidade) -> list:
    """Pastas (relativas ao vault, como o índice as guarda) das fichas que o papel vê."""
    base = Path(settings.vault_dir).resolve()
    fora = fichas_fora(base, settings.fichas_indexadas())  # fora do vault o índice as guarda como `fichas/<slug>`
    pastas = []
    for pasta in _fichas():
        if acesso.ve_projeto(ident, _campos(pasta / "ficha.md")[0]):
            try:
                pastas.append(PREFIXO_FICHAS + pasta.name if fora else pasta.resolve().relative_to(base).as_posix())
            except ValueError:
                continue
    return pastas


async def chat(request: Request) -> JSONResponse:
    from core import conversa
    corpo = await _json(request)
    pergunta = (corpo or {}).get("pergunta")
    if not isinstance(pergunta, str) or not pergunta.strip() or len(pergunta) > MAX_PERGUNTA:
        return JSONResponse({"erro": f"pergunta vazia ou acima de {MAX_PERGUNTA} caracteres"}, status_code=400)
    ident = request.state.identidade
    contexto = None
    if corpo.get("demanda"):
        d = _servico().get_demand(str(corpo["demanda"]).strip().upper())
        if not _ve(request, d):
            return JSONResponse({"erro": "demanda não encontrada"}, status_code=404)
        contexto = f"Demanda {d.id}: {d.title} (fase {d.phase.value}; triagem {_triagem(d)['estado']})"
    pastas = _pastas_visiveis(ident)

    def executar() -> JSONResponse:
        t = _orcamento()
        if t is None and ident.papel != "mantenedor":
            return JSONResponse({"erro": "teto do chat atingido"}, status_code=429)  # sem perfil de orçamento: fecha
        try:
            db = _db_orcamento()
            restante = None if t is None else restante_do_papel(db, t.config, ident.papel, _agora())
            if restante is not None and restante <= 0:
                return JSONResponse({"erro": "teto do chat atingido"}, status_code=429)
            r = conversa.responder(pergunta, contexto, ident, retriever=_retriever(), pastas=pastas)
            return JSONResponse({k: r[k] for k in ("resposta", "fontes", "custo_usd")})
        finally:
            if t is not None:
                t.close()

    if ident.papel == "mantenedor":
        return await run_in_threadpool(executar)
    # shortcut: a trava vale só neste processo; com vários workers o teto pode estourar por uma resposta,
    # trocar por uma reserva no banco se o painel passar a rodar com mais de um
    def travado():
        with _trava_chat:
            return executar()
    return await run_in_threadpool(travado)


@so_mantenedor
async def saude(request: Request) -> JSONResponse:
    from core import pausa, pulsos
    from core.nucleo import banco
    db, agora = settings.demands_db, _agora()
    banco.preparar(db)
    atrasados = pulsos.atrasados(db, agora)
    bloqueios, lentas = pulsos.resumo_travas(db, agora)
    return JSONResponse({
        "servicos": [{"servico": s, "ultimo_pulso": em, "atrasado": s in atrasados}
                     for s, em in sorted(pulsos.ultimos(db).items())],
        "travas_hoje": {"bloqueios": bloqueios, "lentas": lentas},
        "pausado": pausa.pausado(db),
    })


@so_mantenedor
async def responder_execucao(request: Request) -> JSONResponse:
    corpo = await _json(request)
    if corpo is None:
        return JSONResponse({"erro": "envie JSON"}, status_code=415)
    try:
        eid = int(request.path_params["id"])
    except ValueError:
        return JSONResponse({"erro": "execução não encontrada"}, status_code=404)
    resposta, passo = corpo.get("resposta"), corpo.get("passo")
    if resposta not in ("aprovada", "recusada"):
        return JSONResponse({"erro": "resposta deve ser aprovada ou recusada"}, status_code=400)
    if not isinstance(passo, str) or not passo:
        return JSONResponse({"erro": "diga qual parada você está respondendo"}, status_code=400)
    try:
        motor.responder(settings.demands_db, eid, resposta, ator(request), _agora(), motivo=_motivo(corpo, False),
                        passo_esperado=passo)
    except KeyError:
        return JSONResponse({"erro": "execução não encontrada"}, status_code=404)
    except TransicaoInvalida:
        return JSONResponse({"erro": "esta execução não espera resposta"}, status_code=409)
    exs = Execucoes(settings.demands_db)
    item = next(i for i in exs.listar(500) if i[0].id == eid)
    return JSONResponse(_execucao_json(*item))


# -- atuando e pendências -------------------------------------------------------------------------------------

# Ativo = o agente está com a execução na mão: triada ou em execução, com dono. `aguardando_aprovacao` espera gente.
ESTADOS_ATIVOS = (Estado.TRIADA.value, Estado.EM_EXECUCAO.value)


@so_mantenedor
async def atuando(request: Request) -> JSONResponse:
    from core import orquestrador
    from core.nucleo import banco
    db = settings.demands_db
    banco.preparar(db)
    c = banco.conectar(db)
    try:
        donos = c.execute("SELECT dono, COUNT(*), MAX(atualizada) FROM execucoes WHERE dono != '' AND estado IN (?, ?)"
                          " GROUP BY dono ORDER BY dono", ESTADOS_ATIVOS).fetchall()
        desde = dict(c.execute("SELECT demanda, quando FROM orquestrador_espera").fetchall())
    finally:
        c.close()
    return JSONResponse({"donos": [{"dono": d, "execucoes_ativas": n, "ultima": u} for d, n, u in donos],
                         "esperando": [{"demanda": d, "motivo": m, "desde": desde.get(d, "")}
                                       for d, m in orquestrador.esperando(db)]})


async def pendencias(request: Request) -> JSONResponse:
    """O que espera decisão do mantenedor. Execução e aprovação de agente são só dele; a colaboradora recebe lista
    vazia até as aprovações de rascunho chegarem com as skills."""
    from core.nucleo import banco
    if request.state.identidade.papel != "mantenedor":
        return JSONResponse({"pendencias": []})
    db, agora = settings.demands_db, _agora().isoformat(timespec="seconds")
    banco.preparar(db)
    itens = [{"tipo": "proposta", "id": p["caminho"], "titulo": p["titulo"], "desde": p["coletado_em"],
              "link": "/caixa"} for p in inbox.listar(settings.vault_dir)]
    c = banco.conectar(db)
    try:
        abertas = c.execute("SELECT id, demanda, tipo, descricao, criada, execucao_id FROM aprovacoes"
                            " WHERE respondida_em IS NULL AND expira > ? ORDER BY id", (agora,)).fetchall()
        cobertas = {a[5] for a in abertas if a[5] is not None}  # a aprovação já representa a execução parada
        for id_, cp, atualizada in c.execute("SELECT id, checkpoint, atualizada FROM execucoes WHERE estado = ?"
                                             " ORDER BY id", (Estado.AGUARDANDO_APROVACAO.value,)):
            if id_ in cobertas:
                continue
            try:
                objetivo = str(json.loads(cp).get("objetivo") or "")
            except (ValueError, AttributeError):
                objetivo = ""
            itens.append({"tipo": "execucao", "id": str(id_), "titulo": objetivo or f"execução {id_}",
                          "desde": atualizada, "link": "/execucoes"})
        for id_, demanda, tipo, descricao, criada, _ in abertas:
            itens.append({"tipo": "aprovacao", "id": str(id_), "titulo": descricao or tipo, "desde": criada,
                          "link": f"/demandas/{demanda}"})
    finally:
        c.close()
    return JSONResponse({"pendencias": itens})


def _alvo_visivel(ident: acesso.Identidade, tipo: str, alvo: str) -> bool:
    """O alvo existe e o papel o vê; quem não vê recebe o mesmo 404 de inexistente."""
    if tipo == "demanda":
        d = _servico().get_demand((alvo or "").strip().upper())
        if d is None:
            return False
        projeto = _projeto_da_demanda(d)
        return acesso.ve_demanda(ident, projeto, _ficha_dados(projeto))
    try:
        return _chamado_visivel(ident, fornecedores.ler(settings.demands_db, (alvo or "").strip().upper()))
    except fornecedores.ChamadoInexistente:
        return False


_FOLGA_MULTIPART = 1024 * 1024  # cabeçalhos e campos do multipart, além do arquivo


async def _formulario(request: Request):
    """Lê o corpo com teto e só então monta o formulário; None quando passa do limite."""
    teto = artefatos_core.MAX_ARTEFATO + _FOLGA_MULTIPART
    if int(request.headers.get("content-length") or 0) > teto:
        return None
    corpo = bytearray()
    async for pedaco in request.stream():
        corpo += pedaco
        if len(corpo) > teto:
            return None

    async def receber():
        return {"type": "http.request", "body": bytes(corpo), "more_body": False}
    return await Request(request.scope, receber).form()


async def enviar_artefato(request: Request) -> JSONResponse:
    if not request.headers.get("content-type", "").startswith("multipart/form-data"):
        return JSONResponse({"erro": "esperado multipart/form-data"}, status_code=400)
    form = await _formulario(request)
    if form is None:
        return JSONResponse({"erro": "arquivo grande demais"}, status_code=413)
    arquivo, tipo, alvo = form.get("arquivo"), form.get("tipo"), form.get("alvo")
    if not hasattr(arquivo, "read") or tipo not in ("demanda", "chamado") or not isinstance(alvo, str) or not alvo:
        return JSONResponse({"erro": "informe arquivo, tipo (demanda ou chamado) e alvo"}, status_code=400)
    alvo = alvo.strip().upper()  # o id canônico serve à checagem, ao vínculo e à consulta
    if not _alvo_visivel(request.state.identidade, tipo, alvo):
        return JSONResponse({"erro": "alvo não encontrado"}, status_code=404)
    try:
        r = artefatos_core.guardar(settings.demands_db, settings.artefatos_dir, await arquivo.read(),
                                   arquivo.filename or "", (tipo, alvo), ator(request), _agora())
    except artefatos_core.GrandeDemais:
        return JSONResponse({"erro": "arquivo grande demais"}, status_code=413)
    except artefatos_core.TipoRecusado:
        return JSONResponse({"erro": "só PNG, JPEG, WebP e PDF"}, status_code=415)
    if tipo == "chamado":
        fornecedores.registrar_artefato(settings.demands_db, alvo, r["nome"], ator(request), _agora())
    return JSONResponse(r, status_code=201)


async def listar_artefatos(request: Request) -> JSONResponse:
    tipo, alvo = request.query_params.get("tipo", ""), request.query_params.get("alvo", "").strip().upper()
    if not _alvo_visivel(request.state.identidade, tipo, alvo):
        return JSONResponse({"erro": "alvo não encontrado"}, status_code=404)
    return JSONResponse({"artefatos": artefatos_core.listar(settings.demands_db, tipo, alvo)})


async def ler_artefato(request: Request) -> Response:
    sha = request.path_params["sha"]
    nao = JSONResponse({"erro": "artefato não encontrado"}, status_code=404)
    try:
        caminho, mime = artefatos_core.abrir(settings.demands_db, settings.artefatos_dir, sha)
    except FileNotFoundError:
        return nao
    ident = request.state.identidade
    # o nome é o do vínculo que o papel vê, nunca o de quem subiu os mesmos bytes antes
    nome = next((n for t, a, n in artefatos_core.vinculos(settings.demands_db, sha) if _alvo_visivel(ident, t, a)), None)
    if nome is None:
        return nao
    return Response(caminho.read_bytes(), media_type=mime, headers={
        "Content-Disposition": f"inline; filename*=UTF-8''{quote(nome)}", "Content-Security-Policy": "sandbox"})


# -- chamados (fornecedor manual) ----------------------------------------------------------------------------

def _chamado_visivel(ident: acesso.Identidade, ch: Dict[str, Any]) -> bool:
    projeto = ch["projeto"] or None
    return acesso.ve_demanda(ident, projeto, _ficha_dados(projeto))


def _chamado_ou_none(request: Request) -> Optional[Dict[str, Any]]:
    """O chamado existe e o papel vê o projeto dele; quem não vê recebe o mesmo 404 de inexistente."""
    try:
        ch = fornecedores.ler(settings.demands_db, request.path_params["id"].strip().upper())
    except fornecedores.ChamadoInexistente:
        return None
    return ch if _chamado_visivel(request.state.identidade, ch) else None


_SEM_CHAMADO = JSONResponse({"erro": "chamado não encontrado"}, status_code=404)


async def listar_chamados(request: Request) -> JSONResponse:
    ident = request.state.identidade
    return JSONResponse({"chamados": [c for c in fornecedores.listar(settings.demands_db) if _chamado_visivel(ident, c)]})


async def criar_chamado(request: Request) -> JSONResponse:
    corpo = await _json(request)
    if corpo is None:
        return JSONResponse({"erro": "envie JSON"}, status_code=415)
    titulo, projeto = corpo.get("titulo"), corpo.get("projeto") or ""
    if not isinstance(titulo, str) or not titulo.strip() or not isinstance(projeto, str):
        return JSONResponse({"erro": "informe o título"}, status_code=400)
    if not _chamado_visivel(request.state.identidade, {"projeto": projeto.strip()}):
        return JSONResponse({"erro": "projeto não encontrado"}, status_code=404)
    if projeto.strip() and _ficha_dados(projeto.strip()) is None:
        return JSONResponse({"erro": "projeto não encontrado"}, status_code=404)
    ch = fornecedores.criar(settings.demands_db, titulo.strip()[:200], projeto.strip(), ator(request), _agora())
    return JSONResponse(ch, status_code=201)


async def ler_chamado(request: Request) -> JSONResponse:
    ch = _chamado_ou_none(request)
    if ch is None:
        return _SEM_CHAMADO
    return JSONResponse({**ch, "eventos": fornecedores.eventos(settings.demands_db, ch["id"]),
                         "artefatos": artefatos_core.listar(settings.demands_db, "chamado", ch["id"])})


async def estado_do_chamado(request: Request) -> JSONResponse:
    corpo = await _json(request)
    if corpo is None:
        return JSONResponse({"erro": "envie JSON"}, status_code=415)
    ch = _chamado_ou_none(request)
    if ch is None:
        return _SEM_CHAMADO
    try:
        novo = fornecedores.mudar_estado(settings.demands_db, ch["id"], str(corpo.get("estado")), ator(request), _agora())
    except ValueError as exc:
        return JSONResponse({"erro": str(exc)}, status_code=400)
    except fornecedores.TransicaoInvalida as exc:
        return JSONResponse({"erro": f"mudança não permitida: {exc}"}, status_code=409)
    return JSONResponse(novo)


async def comentar_chamado(request: Request) -> JSONResponse:
    corpo = await _json(request)
    if corpo is None:
        return JSONResponse({"erro": "envie JSON"}, status_code=415)
    ch = _chamado_ou_none(request)
    if ch is None:
        return _SEM_CHAMADO
    texto = corpo.get("texto")
    if not isinstance(texto, str) or not texto.strip():
        return JSONResponse({"erro": "escreva o comentário"}, status_code=400)
    fornecedores.comentar(settings.demands_db, ch["id"], texto.strip()[:2000], ator(request), _agora())
    return JSONResponse({"ok": True}, status_code=201)


async def ingerir_chamado(request: Request) -> JSONResponse:
    ch = _chamado_ou_none(request)
    if ch is None:
        return _SEM_CHAMADO
    try:
        fornecedores.ingerir(settings.demands_db, _servico(), ch["id"], ator(request), _agora())
    except fornecedores.JaIngerido:
        return JSONResponse({"erro": "chamado já virou demanda"}, status_code=409)
    return JSONResponse(fornecedores.ler(settings.demands_db, ch["id"]))


async def listar_fornecedores(request: Request) -> JSONResponse:
    return JSONResponse({"fornecedores": [fornecedores.Manual.nome]})


async def nao_encontrada(request: Request) -> JSONResponse:
    """Rota de API desconhecida não cai no fallback da SPA."""
    return JSONResponse({"erro": "rota não encontrada"}, status_code=404)


async def eu(request: Request) -> JSONResponse:
    i = request.state.identidade
    return JSONResponse({"email": i.email, "papel": i.papel})


@so_mantenedor
async def google_retorno(request: Request) -> Response:
    """Volta do Google depois do link do `cli.py sinais-conectar`; guarda a autorização e não mostra segredo."""
    from core import google_conector
    q = request.query_params
    if q.get("error"):
        texto, status = f"O Google não autorizou ({q['error'][:40]}). Peça outro link.", 400
    else:
        try:
            await run_in_threadpool(google_conector.concluir, Path(settings.demands_db).parent,
                                    q.get("code", ""), q.get("state", ""))
            texto, status = "Google conectado. A confirmação chega no Telegram em até 2 minutos. Pode fechar.", 200
        except google_conector.ConectorFalhou as exc:
            texto, status = f"Não conectou: {exc}.", 400
    from html import escape  # o erro vem da query string
    return Response(f"<!doctype html><meta charset=utf-8><title>HuggsOS</title><p>{escape(texto)}</p>", status_code=status,
                    media_type="text/html")


_producao: Dict[str, Any] = {}


def _identificador_do_ambiente(token: Optional[str]) -> acesso.Identidade:
    """Modo local só fora do socket de produção; com PAINEL_UDS definido o JWT é sempre exigido."""
    local = os.environ.get("HUGGSOS_ACESSO_LOCAL")
    if local and not os.environ.get("PAINEL_UDS"):
        if local not in acesso.PAPEIS:
            raise acesso.AcessoNegado(401, "papel local inválido")
        return acesso.Identidade("local@exemplo.test", local)  # type: ignore[arg-type]
    equipe, aud, papeis = (os.environ.get(v) for v in ("HUGGSOS_ACCESS_EQUIPE", "HUGGSOS_ACCESS_AUD", "HUGGSOS_PAPEIS"))
    if not (equipe and aud and papeis):
        raise acesso.AcessoNegado(401, "acesso não configurado")  # sem configuração, recusa
    if "chaves" not in _producao:
        _producao["chaves"] = acesso.ChavesAccess(equipe)
    return acesso.identificar(token, chaves=_producao["chaves"], audiencia=aud, mapa=acesso.ler_mapa(Path(papeis)),
                              agora=_agora())


class _Identidade(BaseHTTPMiddleware):
    """Toda rota `/api/` exige identidade; o front estático passa (o Access já o protege na borda)."""

    def __init__(self, app, identificador):
        super().__init__(app)
        self._identificador = identificador

    async def dispatch(self, request, call_next):
        if request.url.path == "/api" or request.url.path.startswith("/api/"):
            try:
                # a busca das chaves é bloqueante: fora do laço de eventos
                request.state.identidade = await run_in_threadpool(
                    self._identificador, request.headers.get(acesso.CABECALHO))
            except acesso.AcessoNegado as exc:
                return JSONResponse({"erro": "acesso negado"}, status_code=exc.status)
        return await call_next(request)


class _Cabecalhos(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        resposta = await call_next(request)
        resposta.headers["X-Frame-Options"] = "DENY"
        resposta.headers["X-Content-Type-Options"] = "nosniff"
        resposta.headers["Referrer-Policy"] = "no-referrer"
        if request.url.path.startswith("/api/"):
            resposta.headers["Cache-Control"] = "no-store"
        return resposta


def criar_app(web_dir: Path = WEB_DIR, identificador=None) -> Starlette:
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
        Route("/api/eu", eu),
        Route("/api/google/retorno", google_retorno),
        Route("/api/estado", estado),
        Route("/api/propostas", propostas),
        Route("/api/propostas/aprovar", aprovar, methods=["POST"]),
        Route("/api/propostas/recusar", recusar, methods=["POST"]),
        Route("/api/nota", nota),
        Route("/api/recentes", recentes),
        Route("/api/busca", busca),
        Route("/api/projetos", projetos),
        Route("/api/projetos/{slug}", projeto),
        Route("/api/demandas", demandas),
        Route("/api/demandas/{id}", demanda),
        Route("/api/demandas/{id}/fase", mudar_fase, methods=["POST"]),
        Route("/api/demandas/{id}/bloquear", bloquear, methods=["POST"]),
        Route("/api/demandas/{id}/desbloquear", desbloquear, methods=["POST"]),
        Route("/api/demandas/{id}/cancelar", cancelar, methods=["POST"]),
        Route("/api/artefatos", enviar_artefato, methods=["POST"]),
        Route("/api/artefatos", listar_artefatos),
        Route("/api/artefatos/{sha}", ler_artefato),
        Route("/api/chamados", listar_chamados),
        Route("/api/chamados", criar_chamado, methods=["POST"]),
        Route("/api/chamados/{id}", ler_chamado),
        Route("/api/chamados/{id}/estado", estado_do_chamado, methods=["POST"]),
        Route("/api/chamados/{id}/comentario", comentar_chamado, methods=["POST"]),
        Route("/api/chamados/{id}/ingerir", ingerir_chamado, methods=["POST"]),
        Route("/api/fornecedores", listar_fornecedores),
        Route("/api/execucoes", execucoes),
        Route("/api/custo", custo),
        Route("/api/saude", saude),
        Route("/api/atuando", atuando),
        Route("/api/pendencias", pendencias),
        Route("/api/chat", chat, methods=["POST"]),
        Route("/api/execucoes/{id}/responder", responder_execucao, methods=["POST"]),
        Route("/api/confirmacoes/{codigo}", confirmacao),
        Route("/api/confirmacoes/{codigo}", responder_confirmacao, methods=["POST"]),
        Route("/api", nao_encontrada),
        Route("/api/{resto:path}", nao_encontrada),
        Route("/", front),
        Route("/{caminho:path}", front),
    ]
    return Starlette(routes=rotas, middleware=[Middleware(_Cabecalhos),
                                           Middleware(_Identidade, identificador=identificador or _identificador_do_ambiente)])


app = criar_app()


if __name__ == "__main__":
    import uvicorn
    soquete = os.environ.get("PAINEL_UDS")
    if not soquete:
        raise SystemExit("defina PAINEL_UDS com o caminho do socket Unix")
    uvicorn.run(app, uds=soquete, proxy_headers=False, server_header=False)
