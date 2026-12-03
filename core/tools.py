"""Implementações das ferramentas do corretor (sem política: quem decide é core.policy)."""
import asyncio
import json
import re
import sqlite3
from datetime import datetime, timezone
from typing import Any, Callable, Dict

from config import settings
from core import evidence
from core.evidence_store import EvidenceStore
from core.indice_texto import IndiceTexto
from core.retriever import BrainRetriever


async def search_knowledge(query: str, category: str = None) -> dict:
    """Busca no índice de texto do vault."""
    retriever = BrainRetriever()
    result = retriever.query(query, limit=5, category=category, include_content=True)
    sources = result.get("sources", [])
    return {
        "tool": "search_knowledge_base",
        "query": query,
        "total": len(sources),
        "sources": [
            {
                "document": s.get("file_path") or "",
                "title": s.get("doc_title") or "",
                "section": s.get("section") or "",
                "score": round(s.get("score", 0), 3),
                "excerpt": (s.get("content") or "")[:200],
            }
            for s in sources
        ],
    }


async def get_adr(identifier: str) -> dict:
    """Recupera uma ADR pelo número ou nome."""
    adrs_dir = settings.adrs_dir
    matches = list(adrs_dir.glob(f"*{identifier}*.md"))
    if not matches:
        all_adrs = [f.name for f in adrs_dir.glob("*.md")]
        return {"tool": "get_adr", "found": False, "available": all_adrs}
    content = matches[0].read_text(encoding="utf-8")
    return {
        "tool": "get_adr",
        "found": True,
        "file": matches[0].name,
        "excerpt": content[:500],
        "total_lines": content.count("\n"),
    }


async def get_brain_status() -> dict:
    """Estado do índice de busca e do vault."""
    stats = IndiceTexto().estatisticas()
    vault = settings.vault_dir
    return {
        "tool": "get_brain_status",
        "indice": str(settings.index_path),
        "notas": stats.get("arquivos", 0),
        "trechos": stats.get("points_count", 0),
        "esquema": stats.get("esquema"),
        "notas_no_vault": len(list(vault.rglob("*.md"))) if vault.is_dir() else 0,
    }


async def list_rules_with_evidence() -> dict:
    """Lista regras de negócio com evidências."""
    try:
        rules = evidence.list_rules(evidence.load_definitions(), EvidenceStore())
        return {
            "tool": "list_rules",
            "total": len(rules),
            "rules": [
                {
                    "id": r.get("id", ""),
                    "title": r.get("title", ""),
                    "status": r.get("state", "unknown"),  # "state" from evidence.list_rules() (fix: was "last_result")
                }
                for r in rules[:10]
            ],
        }
    except Exception as exc:
        return {"tool": "list_rules", "error": type(exc).__name__}


async def get_system_doc(system_name: str) -> dict:
    """Documentação de um sistema."""
    name = (system_name or "").lower().strip()
    system_file = settings.systems_dir / f"{name}.md"
    if not system_file.exists():
        available = [f.stem for f in settings.systems_dir.glob("*.md")]
        return {"tool": "get_system_architecture", "found": False, "available": available}
    content = system_file.read_text(encoding="utf-8")
    return {
        "tool": "get_system_architecture",
        "found": True,
        "system": name,
        "excerpt": content[:500],
        "total_lines": content.count("\n"),
    }


async def read_vault_file(path: str) -> dict:
    """Lê um arquivo do vault."""
    vault = settings.vault_dir
    target = (vault / path).resolve()
    if not target.is_relative_to(vault.resolve()) or not target.is_file():
        return {"tool": "read_vault_file", "found": False, "path": path}
    content = target.read_text(encoding="utf-8")
    return {
        "tool": "read_vault_file",
        "found": True,
        "path": path,
        "lines": content.count("\n"),
        "excerpt": content[:800],
    }


async def propose_note(origem: str, titulo: str, corpo: str, trecho: str = None) -> dict:
    """Grava uma proposta na caixa de entrada do vault (core.inbox)."""
    from core import inbox
    try:
        caminho = inbox.propor(settings.vault_dir, origem, titulo, corpo, trecho)
    except inbox.PropostaRecusada as exc:
        return {"tool": "propose_note", "ok": False, "erro": str(exc)}
    return {"tool": "propose_note", "ok": True,
            "caminho": caminho.relative_to(settings.vault_dir).as_posix()}


async def list_proposals(origem: str = None) -> dict:
    """Propostas pendentes da caixa de entrada."""
    from core import inbox
    try:
        itens = inbox.listar(settings.vault_dir, origem)
    except inbox.PropostaRecusada as exc:
        return {"tool": "list_proposals", "ok": False, "erro": str(exc)}
    return {"tool": "list_proposals", "ok": True, "total": len(itens), "propostas": itens}


MAX_TITULO = 120
MAX_DESCRICAO = 4000
MAX_DEMANDAS_DIA = 5
ORIGEM_OPENBOT = "openbot"
_ID_DEMANDA = re.compile(r"DEM-\d{3,}")


async def abrir_demanda(titulo: str, descricao: str = "") -> dict:
    """Abre uma demanda em intake vinda do OpenBot; no máximo MAX_DEMANDAS_DIA por dia (horário de Brasília)."""
    from core.briefing import BRASILIA
    from core.demand_lifecycle import DemandLifecycleService
    from core.eventos import registrar_em
    from core.nucleo import banco
    titulo, descricao = (titulo or "").strip(), (descricao or "").strip()
    if not 1 <= len(titulo) <= MAX_TITULO:
        return {"tool": "abrir_demanda", "ok": False, "erro": f"título deve ter de 1 a {MAX_TITULO} caracteres"}
    if len(descricao) > MAX_DESCRICAO:
        return {"tool": "abrir_demanda", "ok": False, "erro": f"descrição passa de {MAX_DESCRICAO} caracteres"}
    svc = DemandLifecycleService(settings.demands_db)
    banco.preparar(settings.demands_db)
    agora = datetime.now(timezone.utc)
    hoje = agora.astimezone(BRASILIA).date()
    c = banco.conectar(settings.demands_db)
    try:
        criadas = c.execute("SELECT created_at FROM demands WHERE source = ?", (ORIGEM_OPENBOT,)).fetchall()
    finally:
        c.close()
    # o servidor atende uma chamada por vez entre a contagem e a criação (nada aqui espera com await)
    if sum(datetime.fromisoformat(q).astimezone(BRASILIA).date() == hoje for (q,) in criadas) >= MAX_DEMANDAS_DIA:
        return {"tool": "abrir_demanda", "ok": False,
                "erro": f"limite de {MAX_DEMANDAS_DIA} por dia vindas do OpenBot atingido; tente amanhã"}
    d = svc.create_demand(titulo, descricao, source=ORIGEM_OPENBOT)
    c = banco.conectar(settings.demands_db)
    try:
        with c:
            registrar_em(c, d.id, "openbot.abriu", ORIGEM_OPENBOT, {"origem": ORIGEM_OPENBOT}, agora=agora)
    finally:
        c.close()
    return {"tool": "abrir_demanda", "ok": True, "id": d.id, "fase": d.phase.value}


async def estado_demanda(id: str) -> dict:
    """Fase, trilha, artefatos, última decisão da política e bloqueio de uma demanda."""
    from core.demand_lifecycle import DemandLifecycleService, Phase
    from core.nucleo import banco
    id = (id or "").strip().upper() if isinstance(id, str) else ""
    if not _ID_DEMANDA.fullmatch(id):
        return {"tool": "estado_demanda", "ok": False, "erro": "id fora do formato DEM-NNN"}
    d = DemandLifecycleService(settings.demands_db).get_demand(id)
    if d is None:
        return {"tool": "estado_demanda", "ok": False, "erro": f"demanda {id} não encontrada"}
    triagem = (d.artefacts or {}).get("triagem")
    c = banco.conectar(settings.demands_db)
    try:
        linha = c.execute("SELECT aprova, motivos, quando FROM decisoes_politica WHERE demanda = ?"
                          " ORDER BY id DESC LIMIT 1", (id,)).fetchone()
    except sqlite3.OperationalError:  # banco sem o núcleo preparado: nenhuma decisão ainda
        linha = None
    finally:
        c.close()
    bloqueada = d.phase == Phase.BLOCKED
    return {"tool": "estado_demanda", "ok": True, "id": d.id, "titulo": d.title, "fase": d.phase.value,
            "trilha": triagem.get("trilha") if isinstance(triagem, dict) else None,
            "artefatos": sorted(d.artefacts or {}),
            "ultima_decisao": {"aprova": bool(linha[0]), "motivos": json.loads(linha[1]), "quando": linha[2]}
            if linha else None,
            "bloqueada": bloqueada,
            "motivo_bloqueio": (d.blocked_metadata or {}).get("waiting_on") if bloqueada else None}


async def get_rule_evidence(rule_id: str) -> dict:
    """Estado de uma regra e seus playbooks (últimas execuções)."""
    defs = evidence.load_definitions()
    store = EvidenceStore()
    payload = evidence.rule_evidence(defs, store, rule_id)
    if "error" in payload:
        return {"tool": "get_rule_evidence", "found": False, "rule_id": rule_id}
    row = next((r for r in evidence.list_rules(defs, store) if r["id"] == rule_id), {})
    return {
        "tool": "get_rule_evidence",
        "found": True,
        "rule_id": rule_id,
        "state": row.get("state", "unknown"),
        "playbooks": payload["playbooks"],
    }


async def run_safe_command(command: str) -> dict:
    """Executa o comando no servidor via SSH. A política já aprovou o comando."""
    try:
        from mcp_servers.command_gateway_mcp import _exec_command
    except ImportError as exc:
        return {"tool": "run_safe_command", "command": command, "success": False,
                "error": f"SSH indisponível: {type(exc).__name__}"}
    res = await asyncio.to_thread(_exec_command, command)  # copia o contexto: o rastro filho se anexa
    return {
        "tool": "run_safe_command",
        "command": command,
        "success": res["success"],
        "exit_code": res["exit_code"],
        "stdout": res["stdout"],
        "stderr": res["stderr"],
    }


# Argumentos que carregam conteúdo da pessoa: o rastro do broker guarda só o tamanho deles.
CONTENT_ARGS: Dict[str, frozenset] = {
    "propose_note": frozenset({"corpo", "trecho"}),
    "abrir_demanda": frozenset({"descricao"}),
}

IMPLEMENTATIONS: Dict[str, Callable[..., Any]] = {
    "search_knowledge_base": search_knowledge,
    "get_adr": get_adr,
    "get_brain_status": get_brain_status,
    "list_rules": list_rules_with_evidence,
    "get_rule_evidence": get_rule_evidence,
    "get_system_architecture": get_system_doc,
    "read_vault_file": read_vault_file,
    "propose_note": propose_note,
    "list_proposals": list_proposals,
    "abrir_demanda": abrir_demanda,
    "estado_demanda": estado_demanda,
    "run_safe_command": run_safe_command,
}
