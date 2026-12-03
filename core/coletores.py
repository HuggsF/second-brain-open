"""Coletores: mensagens que o mantenedor manda ao bot no Telegram e commits dos repositórios configurados.

O texto coletado fica só na tabela `coletas` do banco local, por 30 dias, para o detector de recorrência; não vai
para `eventos` (que não guarda conteúdo). Cada coleta tem (fonte, id externo) único: coletar de novo não duplica.
O canal de mensagens é o Telegram, que substituiu o WhatsApp (ADR-007): sem Evolution nem Docker.
"""
from __future__ import annotations

import os
import re
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable, Optional

import httpx

from core import avisos
from core.nucleo import banco

RETENCAO = timedelta(days=30)
MAX_TEXTO = 2000
_TABELA = ("CREATE TABLE IF NOT EXISTS coletas (id INTEGER PRIMARY KEY AUTOINCREMENT, fonte TEXT NOT NULL,"
           " id_externo TEXT NOT NULL, quando TEXT NOT NULL, texto TEXT NOT NULL, UNIQUE (fonte, id_externo))")
_OFFSET = "coletor-telegram-offset"
_SHA = re.compile(r"^[0-9a-f]{40}$")


def _iso(t: datetime) -> str:
    return t.astimezone(timezone.utc).isoformat(timespec="seconds")


def preparar(db_path: Path) -> None:
    banco.preparar(db_path)
    c = banco.conectar(db_path)
    try:
        with c:
            c.execute(_TABELA)
    finally:
        c.close()


def guardar(db_path: Path, itens: Iterable[tuple[str, str, str, str]], agora: datetime) -> int:
    """(fonte, id_externo, quando, texto); devolve quantas eram novas. Apaga o que passou da retenção."""
    preparar(db_path)
    c = banco.conectar(db_path)
    try:
        with c:
            novas = 0
            for fonte, id_externo, quando, texto in itens:
                texto = (texto or "").strip()[:MAX_TEXTO]
                if texto:
                    novas += c.execute("INSERT OR IGNORE INTO coletas (fonte, id_externo, quando, texto)"
                                       " VALUES (?, ?, ?, ?)", (fonte, id_externo, quando, texto)).rowcount
            c.execute("DELETE FROM coletas WHERE quando < ?", (_iso(agora - RETENCAO),))
            return novas
    finally:
        c.close()


def recentes(db_path: Path, desde: datetime) -> list[tuple[str, str, str]]:
    """(fonte, quando, texto) desde *desde*."""
    preparar(db_path)
    c = banco.conectar(db_path)
    try:
        return c.execute("SELECT fonte, quando, texto FROM coletas WHERE quando >= ? ORDER BY quando",
                         (_iso(desde),)).fetchall()
    finally:
        c.close()


def _offset(db_path: Path) -> int:
    c = banco.conectar(db_path)
    try:
        linha = c.execute("SELECT evento_id FROM posicoes WHERE consumidor = ?", (_OFFSET,)).fetchone()
        return int(linha[0]) if linha else 0
    finally:
        c.close()


def _gravar_offset(db_path: Path, offset: int) -> None:
    c = banco.conectar(db_path)
    try:
        with c:
            c.execute("INSERT INTO posicoes (consumidor, evento_id) VALUES (?, ?) ON CONFLICT(consumidor)"
                      " DO UPDATE SET evento_id = MAX(evento_id, excluded.evento_id)", (_OFFSET, offset))
    finally:
        c.close()


def coletar_telegram(db_path: Path, agora: datetime, cliente: Optional[httpx.Client] = None) -> int:
    """Mensagens de texto do chat do mantenedor ao bot; de outro chat, ignoradas. O offset só anda depois de gravar."""
    chat, token = avisos.credenciais()
    preparar(db_path)
    offset = _offset(db_path)
    cliente = cliente or httpx.Client(timeout=30)
    try:
        resposta = cliente.get(f"{avisos._API}/bot{token}/getUpdates",
                               params={"offset": offset, "timeout": 0, "allowed_updates": '["message"]'})
    except httpx.HTTPError as exc:
        raise avisos.AvisoFalhou(f"Telegram fora de alcance ({type(exc).__name__})") from None
    finally:
        cliente.close()
    if resposta.status_code != 200:
        raise avisos.AvisoFalhou(f"Telegram respondeu {resposta.status_code}")
    try:
        atualizacoes = resposta.json().get("result") or []
    except ValueError:
        raise avisos.AvisoFalhou("Telegram respondeu algo que não é JSON") from None
    itens, maior = [], offset - 1
    for at in atualizacoes:
        uid = at.get("update_id")
        if not isinstance(uid, int):
            continue
        maior = max(maior, uid)
        msg = at.get("message") or {}
        texto = msg.get("text")
        if str((msg.get("chat") or {}).get("id")) != chat or not isinstance(texto, str) or texto.startswith("/"):
            continue
        quando = datetime.fromtimestamp(int(msg.get("date") or 0), timezone.utc)
        itens.append(("telegram", str(uid), _iso(quando), texto))
    novas = guardar(db_path, itens, agora)
    if maior >= offset:
        _gravar_offset(db_path, maior + 1)
    return novas


def coletar_commits(db_path: Path, repos: list[Path], agora: datetime, dias: int = 14,
                    git: str = "git") -> int:
    """Assunto dos commits dos últimos *dias* de cada repositório (sem shell; caminho que não é repo é pulado)."""
    itens = []
    for repo in repos:
        try:
            saida = subprocess.run([git, "-C", str(repo), "log", f"--since={dias}.days", "--no-merges",
                                    "--format=%H%x1f%cI%x1f%s"], capture_output=True, text=True, timeout=60,
                                   encoding="utf-8")
        except (OSError, subprocess.TimeoutExpired):
            continue
        if saida.returncode != 0:
            continue
        for linha in saida.stdout.splitlines():
            partes = linha.split("\x1f")
            if len(partes) != 3 or not _SHA.match(partes[0]):
                continue
            try:
                quando = _iso(datetime.fromisoformat(partes[1]))
            except ValueError:
                continue
            itens.append((f"git:{Path(repo).name}", partes[0], quando, partes[2]))
    return guardar(db_path, itens, agora)


def repos_configurados() -> list[Path]:
    """`HUGGSOS_REPOS`: caminhos separados por os.pathsep."""
    return [Path(p) for p in os.environ.get("HUGGSOS_REPOS", "").split(os.pathsep) if p.strip()]
