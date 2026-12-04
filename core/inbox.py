"""Caixa de entrada de propostas: coletores e agentes propõem notas, uma pessoa aprova.

Uma proposta é um arquivo `inbox/<origem>/<data>-<slug>.md` com `status: proposta`. Nada aqui
sobrescreve arquivo, apaga arquivo ou escreve fora de `inbox/`.
"""
from __future__ import annotations

import re
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

import yaml

__all__ = ["PropostaRecusada", "MAX_CORPO", "MAX_TRECHO", "DESTINOS", "propor", "listar", "aprovar", "recusar"]

PASTA = "inbox"
RECUSADAS = "_recusadas"
MAX_TITULO = 120
MAX_CORPO = 20_000
MAX_TRECHO = 2_000
_ORIGEM_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,31}$")
# Pastas do vault para onde uma proposta aprovada pode ir.
DESTINOS = ("notas", "decisoes", "daily", "vagas", "historias", "posts")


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
           agora: Optional[datetime] = None, meta: Optional[dict] = None, db: Optional[Path] = None) -> Path:
    """Grava a proposta e devolve o caminho do arquivo criado; `meta` vai para o bloco de metadados (nota)."""
    origem = _origem(origem)
    titulo = _texto(titulo, "título", MAX_TITULO)
    if "\n" in titulo or "\r" in titulo:
        raise PropostaRecusada("título com quebra de linha")
    corpo = _texto(corpo, "corpo", MAX_CORPO)
    if trecho is not None:
        trecho = _texto(trecho, "trecho", MAX_TRECHO)
    agora = (agora or datetime.now(timezone.utc)).astimezone(timezone.utc)
    if meta is not None:
        from core import metadados  # falha antes de gravar o arquivo
        from core.protocol import registry
        if registry.validate("enriquecimento@1", meta):
            raise PropostaRecusada("meta inválido")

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
            if meta is not None:
                try:
                    from config import settings
                    metadados.gravar(db or settings.demands_db, "nota", destino.relative_to(vault).as_posix(),
                                     meta, agora)
                except Exception as exc:  # meta só enfeita: a proposta já existe e não pode repetir
                    print(f"aviso: meta da proposta não gravado ({type(exc).__name__})", file=sys.stderr)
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


def _pendente(vault: Path, caminho: str) -> Path:
    """Arquivo de uma proposta pendente dentro de inbox/, ou PropostaRecusada."""
    from core.vault_docs import DocError, resolve_relative
    if not isinstance(caminho, str) or not caminho.replace("\\", "/").startswith(f"{PASTA}/"):
        raise PropostaRecusada("não é uma proposta")
    try:
        arquivo = resolve_relative(Path(vault), caminho)
    except DocError:
        raise PropostaRecusada("caminho inválido") from None
    if arquivo is None:
        raise PropostaRecusada("proposta não encontrada")
    relativo = arquivo.relative_to(Path(vault))
    if RECUSADAS in relativo.parts or _ler_frente(arquivo).get("status") != "proposta":
        raise PropostaRecusada("proposta não está pendente")
    return arquivo


def _mover(origem: Path, pasta: Path, campos: Dict) -> Path:
    """Reescreve o frontmatter com `campos` e cria o arquivo em `pasta` sem sobrescrever nada."""
    texto = origem.read_text(encoding="utf-8")
    _, bloco, corpo = texto.split("---", 2)
    dados = yaml.safe_load(bloco) or {}
    dados.update(campos)
    novo = "---\n" + yaml.safe_dump(dados, allow_unicode=True, sort_keys=False) + "---" + corpo
    pasta.mkdir(parents=True, exist_ok=True)
    for n in range(1, 1000):
        destino = pasta / (origem.name if n == 1 else f"{origem.stem}-{n}{origem.suffix}")
        try:
            with destino.open("x", encoding="utf-8", newline="\n") as arquivo:
                arquivo.write(novo)
        except FileExistsError:
            continue
        origem.unlink()
        return destino
    raise PropostaRecusada("nomes demais iguais no destino")


def aprovar(vault: Path, caminho: str, destino: str, quem: str | None = None) -> Path:
    """Move a proposta para `destino` (uma de DESTINOS) com status 'ativo'."""
    if destino not in DESTINOS:
        raise PropostaRecusada("destino inválido")
    arquivo = _pendente(vault, caminho)
    campos = {"type": destino, "status": "ativo", **({"aprovado_por": quem} if quem else {})}
    return _mover(arquivo, Path(vault) / destino, campos)


def recusar(vault: Path, caminho: str, quem: str | None = None) -> Path:
    """Move a proposta para inbox/_recusadas com status 'recusada'. Nada é apagado."""
    arquivo = _pendente(vault, caminho)
    return _mover(arquivo, Path(vault) / PASTA / RECUSADAS, {"status": "recusada", **({"recusado_por": quem} if quem else {})})
