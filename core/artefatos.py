"""Artefatos (imagem e PDF) anexados a uma demanda ou chamado: um blob por sha256, vários vínculos."""
from __future__ import annotations

import hashlib
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from core import metadados
from core.nucleo import banco

MAX_ARTEFATO = 20 * 1024 * 1024
_SHA = re.compile(r"^[0-9a-f]{64}$")


class TipoRecusado(Exception):
    """Conteúdo que não é PNG, JPEG, WebP nem PDF pela assinatura (415)."""


class GrandeDemais(Exception):
    """Conteúdo acima de MAX_ARTEFATO (413)."""


def detectar_mime(cabeca: bytes) -> str | None:
    if cabeca.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if cabeca.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if cabeca[:4] == b"RIFF" and cabeca[8:12] == b"WEBP":
        return "image/webp"
    if cabeca.startswith(b"%PDF-"):
        return "application/pdf"
    return None


def sha_valido(sha: str) -> bool:
    return bool(_SHA.match(sha or ""))


def _nome_seguro(nome: str) -> str:
    base = re.split(r"[\\/]", nome or "")[-1]
    base = "".join(ch for ch in base if ch.isprintable()).strip()[:120]
    return base if base.strip(".") else "arquivo"


def _caminho(pasta: Path, sha: str) -> Path:
    return Path(pasta) / sha[:2] / sha


def guardar(db: Path, pasta: Path, conteudo: bytes, nome: str, vinculo: tuple[str, str], quem: str,
            agora: datetime) -> dict:
    if len(conteudo) > MAX_ARTEFATO:
        raise GrandeDemais(f"acima de {MAX_ARTEFATO} bytes")
    mime = detectar_mime(conteudo[:16])
    if mime is None:
        raise TipoRecusado("só PNG, JPEG, WebP e PDF")
    sha = hashlib.sha256(conteudo).hexdigest()
    destino = _caminho(pasta, sha)
    if not destino.is_file():
        destino.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=destino.parent, prefix=".tmp-")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(conteudo)
            os.replace(tmp, destino)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise
    quando = agora.astimezone(timezone.utc).isoformat()
    nome = _nome_seguro(nome)
    banco.preparar(db)
    c = banco.conectar(db)
    try:
        with c:
            c.execute("INSERT OR IGNORE INTO arquivos (sha256, mime, tamanho, criado, quem) VALUES (?,?,?,?,?)",
                      (sha, mime, len(conteudo), quando, quem))
            c.execute("INSERT OR IGNORE INTO vinculos (sha256, tipo, alvo, nome, criado, quem) VALUES (?,?,?,?,?,?)",
                      (sha, vinculo[0], str(vinculo[1]), nome, quando, quem))
    finally:
        c.close()
    try:  # meta é enriquecimento: falhar aqui não derruba o anexo
        metadados.gravar(db, "artefato", sha, {"origem": {"tipo": "pessoa", "nome": quem}}, agora)
    except Exception:
        pass
    return {"sha256": sha, "mime": mime, "tamanho": len(conteudo), "nome": nome}


def _consultar(db: Path, sql: str, args: tuple) -> list[tuple]:
    banco.preparar(db)
    c = banco.conectar(db)
    try:
        return c.execute(sql, args).fetchall()
    finally:
        c.close()


def listar(db: Path, tipo: str, alvo: str) -> list[dict]:
    linhas = _consultar(db, "SELECT a.sha256, a.mime, a.tamanho, v.nome, v.criado, v.quem FROM vinculos v"
                            " JOIN arquivos a ON a.sha256 = v.sha256 WHERE v.tipo = ? AND v.alvo = ? ORDER BY v.criado",
                        (tipo, str(alvo)))
    return [dict(zip(("sha256", "mime", "tamanho", "nome", "criado", "quem"), l)) for l in linhas]


def vinculos(db: Path, sha: str) -> list[tuple[str, str, str]]:
    """(tipo, alvo, nome) de cada vínculo: o nome é de quem anexou, nunca do primeiro a subir o blob."""
    return [tuple(l) for l in _consultar(db, "SELECT tipo, alvo, nome FROM vinculos WHERE sha256 = ?", (sha,))]


def abrir(db: Path, pasta: Path, sha: str) -> tuple[Path, str]:
    """Caminho do blob e mime; FileNotFoundError se o sha é inválido ou desconhecido."""
    if not sha_valido(sha):
        raise FileNotFoundError(sha)
    linhas = _consultar(db, "SELECT mime FROM arquivos WHERE sha256 = ?", (sha,))
    caminho = _caminho(pasta, sha)
    if not linhas or not caminho.is_file():
        raise FileNotFoundError(sha)
    return caminho, linhas[0][0]
