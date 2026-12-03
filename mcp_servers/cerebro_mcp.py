"""Servidor MCP do cérebro: busca, leitura e propostas no vault, sempre pelo broker.

Ferramentas para agentes de fora (o OpenBot, o painel): leem o vault e propõem notas na caixa de
entrada; abrem demanda em intake e consultam o estado dela. Nada aqui envia mensagem, publica ou chama serviço externo. A identidade é fixa e a política
central (core.policy) decide cada chamada; o rastro fica no trace-log.
"""
import os
import sys
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from fastmcp import FastMCP

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import broker
from core.trace_middleware import TraceMiddleware

IDENTIDADE = "agent:writer"

mcp = FastMCP("Cérebro")
# O texto das propostas é conteúdo pessoal: o rastro guarda só o tamanho.
mcp.add_middleware(TraceMiddleware("Cérebro", content_args=frozenset({"corpo", "trecho", "descricao"})))


async def _chamar(ferramenta: str, args: Dict[str, Any], task_id: Optional[str]) -> Dict[str, Any]:
    return await broker.call(IDENTIDADE, ferramenta, args, task_id)


@mcp.tool()
async def buscar(pergunta: str, task_id: Optional[str] = None) -> Dict[str, Any]:
    """
    Busca trechos no vault para uma pergunta e devolve cada fonte com o caminho da nota.
    Use antes de responder sobre decisões, vagas, histórias ou o dia a dia da pessoa.
    task_id: optional label that groups this call with others of the same task
    """
    return await _chamar("search_knowledge_base", {"query": pergunta}, task_id)


@mcp.tool()
async def ler_nota(caminho: str, task_id: Optional[str] = None) -> Dict[str, Any]:
    """
    Lê uma nota do vault pelo caminho relativo (ex.: 'daily/2026-12-02.md'), como as fontes de 'buscar'.
    Caminho fora do vault devolve found=false.
    task_id: optional label that groups this call with others of the same task
    """
    return await _chamar("read_vault_file", {"path": caminho}, task_id)


@mcp.tool()
async def propor_nota(origem: str, titulo: str, corpo: str, trecho: Optional[str] = None,
                      task_id: Optional[str] = None) -> Dict[str, Any]:
    """
    Propõe uma nota: grava em inbox/<origem>/ com status 'proposta'. Uma pessoa revisa e aprova.
    origem: quem propõe, em minúsculas e hífens (ex.: 'openbot', 'whatsapp', 'git').
    trecho: opcional, o texto de onde a proposta saiu. Nunca proponha texto escrito por terceiros.
    task_id: optional label that groups this call with others of the same task
    """
    args: Dict[str, Any] = {"origem": origem, "titulo": titulo, "corpo": corpo}
    if trecho is not None:
        args["trecho"] = trecho
    return await _chamar("propose_note", args, task_id)


@mcp.tool()
async def listar_propostas(origem: Optional[str] = None, task_id: Optional[str] = None) -> Dict[str, Any]:
    """
    Lista as propostas pendentes de revisão, da mais recente para a mais antiga; filtra por origem.
    task_id: optional label that groups this call with others of the same task
    """
    args: Dict[str, Any] = {} if origem is None else {"origem": origem}
    return await _chamar("list_proposals", args, task_id)


@mcp.tool()
async def abrir_demanda(titulo: str, descricao: str = "", task_id: Optional[str] = None) -> Dict[str, Any]:
    """
    Abre uma demanda nova em intake (origem openbot) para a esteira triar. Não executa nada.
    titulo: de 1 a 120 caracteres. descricao: até 4 000 caracteres. No máximo 5 por dia.
    task_id: optional label that groups this call with others of the same task
    """
    return await _chamar("abrir_demanda", {"titulo": titulo, "descricao": descricao}, task_id)


@mcp.tool()
async def estado_demanda(id: str, task_id: Optional[str] = None) -> Dict[str, Any]:
    """
    Estado de uma demanda (ex.: 'DEM-001'): fase, trilha, artefatos, última decisão da política e bloqueio.
    task_id: optional label that groups this call with others of the same task
    """
    return await _chamar("estado_demanda", {"id": id}, task_id)


_LOOPBACK = frozenset({"127.0.0.1", "localhost", "::1"})


def endereco_http(valor: str) -> Tuple[str, int]:
    """'host:porta' para o modo HTTP; recusa qualquer host que não seja loopback."""
    host, sep, porta = valor.rpartition(":")
    if not sep:
        raise ValueError("use host:porta")
    host = host[1:-1] if host.startswith("[") and host.endswith("]") else host
    if host not in _LOOPBACK:
        raise ValueError("o cérebro só escuta em loopback")
    if not porta.isdigit() or not 0 < int(porta) < 65536:
        raise ValueError("porta inválida")
    return host, int(porta)


if __name__ == "__main__":
    # Sem CEREBRO_HTTP: stdio, para um cliente que inicia o servidor. Com CEREBRO_HTTP=host:porta:
    # HTTP em loopback, para clientes de outro usuário do sistema (o OpenBot) sem acesso ao vault.
    destino = os.environ.get("CEREBRO_HTTP")
    if destino:
        host, porta = endereco_http(destino)
        mcp.run(transport="http", host=host, port=porta)
    else:
        mcp.run()
