"""Traduz uma linha do `claude -p --output-format stream-json` em um Evento mascarado."""
import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone

from core.tracing import mask_sensitive

LIMITE_SAIDA = 4000
_VOLTA = re.compile(r"resets\s+(.+)$", re.IGNORECASE)


@dataclass(frozen=True)
class Evento:
    tipo: str
    dados: dict = field(default_factory=dict)
    session_id: str | None = None
    final: bool = False


def _texto(valor, limite=None) -> str:
    # um só mascarador (o do trace) para toda string guardada em `dados`
    texto = mask_sensitive(valor if isinstance(valor, str) else json.dumps(valor, ensure_ascii=False, default=str))
    return texto[:limite] if limite else texto


def _volta(valor) -> str | None:
    """Epoch (do rate_limit_event) vira ISO-8601 UTC; texto (do resultado) passa só pelo mascarador."""
    if valor is None:
        return None
    if isinstance(valor, (int, float)) and not isinstance(valor, bool):
        valor = datetime.fromtimestamp(valor, timezone.utc).isoformat()
    return _texto(valor)


def _bloco(bloco: dict) -> dict | None:
    tipo = bloco.get("type")
    if tipo == "text":
        return {"tipo": "texto", "texto": _texto(bloco.get("text", ""))}
    if tipo == "tool_use":
        return {"tipo": "ferramenta", "nome": _texto(bloco.get("name", "")), "entrada": _texto(bloco.get("input", {}))}
    if tipo == "tool_result":
        return {"tipo": "resultado_ferramenta", "saida": _texto(bloco.get("content", ""), LIMITE_SAIDA),
                "is_error": bool(bloco.get("is_error"))}
    return None  # thinking e blocos futuros


def _blocos(msg: dict, sid) -> Evento | None:
    itens = [b for b in ((_bloco(x) for x in (msg.get("content") or []) if isinstance(x, dict))) if b]
    if not itens:
        return None
    primeiro, *resto = itens
    dados = {k: v for k, v in primeiro.items() if k != "tipo"}
    if resto:
        dados["blocos"] = resto
    return Evento(primeiro["tipo"], dados, sid)


def _desconhecido(linha: str, sid=None) -> Evento:
    return Evento("desconhecido", {"linha": _texto(linha, LIMITE_SAIDA)}, sid)


def _rate_limit(info: dict, sid) -> Evento:
    if info.get("status") == "rejected":  # só a recusa encerra; allowed_warning e status novos são aviso
        return Evento("limite_uso", {"volta": _volta(info.get("resetsAt")), "tipo": info.get("rateLimitType")}, sid, True)
    janelas = info.get("unifiedWindows") or {}
    util = {nome: j.get("utilization") for nome, j in janelas.items() if isinstance(j, dict)}
    return Evento("cota", {"tipo": info.get("rateLimitType"), "volta": _volta(info.get("resetsAt")),
                           "status": info.get("status"), "utilizacao": util}, sid)


def _resultado(d: dict, sid) -> Evento:
    texto = d.get("result") if isinstance(d.get("result"), str) else ""
    erro = bool(d.get("is_error"))
    if erro and "limit" in texto.lower():
        m = _VOLTA.search(texto)
        return Evento("limite_uso", {"volta": _volta(m.group(1).strip() if m else None), "texto": _texto(texto)}, sid, True)
    return Evento("fim", {"custo_usd": d.get("total_cost_usd"), "turnos": d.get("num_turns"), "is_error": erro,
                          "resultado": _texto(texto)}, sid, True)


def traduzir(linha: str) -> Evento:
    try:
        d = json.loads(linha)
    except ValueError:
        return _desconhecido(linha)
    if not isinstance(d, dict):
        return _desconhecido(linha)
    sid, tipo = d.get("session_id"), d.get("type")
    sub = d.get("subtype")
    if tipo == "system" and sub == "init":
        return Evento("inicio", {"modelo": _texto(d.get("model", "")), "ferramentas": [_texto(t) for t in d.get("tools") or []]}, sid)
    if tipo == "system" and sub == "api_retry":
        return Evento("nova_tentativa", {"error": _texto(d.get("error", ""))}, sid)
    if tipo in ("assistant", "user") and isinstance(d.get("message"), dict):
        evento = _blocos(d["message"], sid)
        if evento:
            return evento
    if tipo == "rate_limit_event" and isinstance(d.get("rate_limit_info"), dict):
        return _rate_limit(d["rate_limit_info"], sid)
    if tipo == "result":
        return _resultado(d, sid)
    return _desconhecido(linha, sid)
