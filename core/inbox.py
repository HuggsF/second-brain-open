"""Caixa de entrada de propostas: coletores e agentes propõem notas, uma pessoa aprova.

Uma proposta é um arquivo `inbox/<origem>/<data>-<slug>.md` com `status: proposta`. Nada aqui
sobrescreve arquivo, apaga arquivo ou escreve fora de `inbox/`.
"""
from __future__ import annotations

import re
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

import yaml

__all__ = ["PropostaRecusada", "MAX_CORPO", "MAX_TRECHO", "propor", "listar"]

PASTA = "inbox"
RECUSADAS = "_recusadas"
MAX_TITULO = 120
MAX_CORPO = 20_000
MAX_TRECHO = 2_000
_ORIGEM_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,31}$")


class PropostaRecusada(ValueError):
    """A proposta não foi gravada; a mensagem é segura para mostrar a quem chamou."""


def _origem(origem: object) -> str:
    if not isinstance(origem, str) or not _ORIGEM_RE.match(origem):
        raise PropostaRecusada("origem inválida")
    return origem


def _slug(titulo: str) -> str:
    ascii_ = unicodedata.normalize("NFKD", titulo).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_.lower()).strip("-")[:60].strip("-")
    return slug or "proposta"


def _texto(valor: object, nome: str, limite: int) -> str:
    if not isinstance(valor, str) or not valor.strip():
        raise PropostaRecusada(f"{nome} vazio")
    if len(valor) > limite:
        raise PropostaRecusada(f"{nome} maior que {limite} caracteres")
    return valor.strip()


def propor(vault: Path, origem: str, titulo: str, corpo: str, trecho: Optional[str] = None,
           agora: Optional[datetime] = None) -> Path:
    """Grava a proposta e devolve o caminho do arquivo criado."""
    origem = _origem(origem)
    titulo = _texto(titulo, "título", MAX_TITULO)
    if "\n" in titulo or "\r" in titulo:
        raise PropostaRecusada("título com quebra de linha")
    corpo = _texto(corpo, "corpo", MAX_CORPO)
    if trecho is not None:
        trecho = _texto(trecho, "trecho", MAX_TRECHO)
    agora = (agora or datetime.now(timezone.utc)).astimezone(timezone.utc)

    pasta = Path(vault) / PASTA / origem
    pasta.mkdir(parents=True, exist_ok=True)
    base = f"{agora.date().isoformat()}-{_slug(titulo)}"
    frente = yaml.safe_dump({
        "type": "proposta",
        "status": "proposta",
        "date": agora.date().isoformat(),
        "origem": origem,
        "coletado_em": agora.isoformat(),
        "titulo": titulo,
    }, allow_unicode=True, sort_keys=False)
    texto = f"---\n{frente}---\n# {titulo}\n\n{corpo}\n"
    if trecho:
        citado = "\n".join(f"> {linha}" if linha else ">" for linha in trecho.splitlines())
        texto += f"\n## Trecho de origem\n\n{citado}\n"

    for n in range(1, 1000):
        destino = pasta / (f"{base}.md" if n == 1 else f"{base}-{n}.md")
        try:
            with destino.open("x", encoding="utf-8", newline="\n") as arquivo:
                arquivo.write(texto)
            return destino
        except FileExistsError:
            continue
    raise PropostaRecusada("propostas demais com o mesmo título no dia")


def _ler_frente(caminho: Path) -> Dict:
    texto = caminho.read_text(encoding="utf-8")
    if not texto.startswith("---"):
        return {}
    partes = texto.split("---", 2)
    if len(partes) < 3:
        return {}
    dados = yaml.safe_load(partes[1])
    return dados if isinstance(dados, dict) else {}


def listar(vault: Path, origem: Optional[str] = None) -> List[Dict[str, str]]:
    """Propostas pendentes, da mais recente para a mais antiga."""
    raiz = Path(vault) / PASTA
    if origem is not None:
        raiz = raiz / _origem(origem)
    if not raiz.is_dir():
        return []
    itens = []
    for caminho in raiz.rglob("*.md"):
        relativo = caminho.relative_to(Path(vault))
        if RECUSADAS in relativo.parts:
            continue
        try:
            dados = _ler_frente(caminho)
        except (OSError, yaml.YAMLError):
            continue
        if dados.get("status") != "proposta":
            continue
        itens.append({
            "caminho": relativo.as_posix(),
            "origem": str(dados.get("origem", "")),
            "titulo": str(dados.get("titulo", caminho.stem)),
            "coletado_em": str(dados.get("coletado_em", "")),
        })
    itens.sort(key=lambda i: (i["coletado_em"], i["caminho"]), reverse=True)
    return itens
