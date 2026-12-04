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

from core import avisos, pausa
from core.nucleo import banco

RETENCAO = timedelta(days=30)
MAX_TEXTO = 4096  # o maior texto que o Telegram aceita numa mensagem
_TABELA = ("CREATE TABLE IF NOT EXISTS coletas (id INTEGER PRIMARY KEY AUTOINCREMENT, fonte TEXT NOT NULL,"
           " id_externo TEXT NOT NULL, quando TEXT NOT NULL, texto TEXT NOT NULL, UNIQUE (fonte, id_externo))")
_OFFSET = "coletor-telegram-offset"
_VISTO = "coletor-telegram-visto"
SEM_UPDATES = timedelta(days=6)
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


def _posicao(db_path: Path, consumidor: str) -> int:
    c = banco.conectar(db_path)
    try:
        linha = c.execute("SELECT evento_id FROM posicoes WHERE consumidor = ?", (consumidor,)).fetchone()
        return int(linha[0]) if linha else 0
    finally:
        c.close()


def _gravar_posicoes(db_path: Path, valores: dict[str, int]) -> None:
    c = banco.conectar(db_path)
    try:
        with c:
            for consumidor, valor in valores.items():
                c.execute("INSERT INTO posicoes (consumidor, evento_id) VALUES (?, ?) ON CONFLICT(consumidor)"
                          " DO UPDATE SET evento_id = excluded.evento_id", (consumidor, valor))
    finally:
        c.close()


def _do_mantenedor(msg: dict, chat: str) -> bool:
    """Escrita pelo próprio mantenedor no chat dele: nada de outro membro nem de mensagem encaminhada."""
    return (str((msg.get("chat") or {}).get("id")) == chat and str((msg.get("from") or {}).get("id")) == chat
            and not any(k in msg for k in ("forward_origin", "forward_date", "forward_from", "forward_from_chat")))


def coletar_telegram(db_path: Path, agora: datetime, cliente: Optional[httpx.Client] = None, espera: int = 0) -> int:
    """Mensagens de texto que o mantenedor escreveu ao bot. O offset só anda depois de gravar.

    *espera* > 0 é o long polling da ponte: o Telegram segura o pedido até chegar mensagem ou dar o tempo."""
    chat, token = avisos.credenciais()
    preparar(db_path)
    offset = _posicao(db_path, _OFFSET)
    visto = _posicao(db_path, _VISTO)
    if visto and agora.timestamp() - visto > SEM_UPDATES.total_seconds():
        offset = 0  # depois de uma semana sem updates o Bot API sorteia o próximo id; um offset velho o apagaria
    cliente = cliente or httpx.Client(timeout=30 + espera)
    try:
        resposta = cliente.get(f"{avisos._API}/bot{token}/getUpdates",
                               params={"offset": offset, "timeout": espera, "allowed_updates": '["message"]'})
    except httpx.HTTPError as exc:
        raise avisos.AvisoFalhou(f"Telegram fora de alcance ({type(exc).__name__})") from None
    finally:
        cliente.close()
    if resposta.status_code != 200:
        raise avisos.AvisoFalhou(f"Telegram respondeu {resposta.status_code}")
    try:
        corpo = resposta.json()
    except ValueError:
        raise avisos.AvisoFalhou("Telegram respondeu algo que não é JSON") from None
    atualizacoes = corpo.get("result") if isinstance(corpo, dict) else None
    if not isinstance(atualizacoes, list):
        raise avisos.AvisoFalhou("Telegram respondeu sem a lista de updates")
    itens, maior = [], None
    for at in atualizacoes:
        uid = at.get("update_id") if isinstance(at, dict) else None
        if not isinstance(uid, int):
            continue
        maior = uid if maior is None else max(maior, uid)
        msg = at.get("message")
        if not isinstance(msg, dict) or not _do_mantenedor(msg, chat):
            continue
        texto, mid = msg.get("text"), msg.get("message_id")
        # comando de bot (/start) não é conteúdo; só os da pausa passam, para a ponte tratar
        if not isinstance(texto, str) or (texto.startswith("/") and not pausa.comando(texto)) or not isinstance(mid, int):
            continue
        quando = datetime.fromtimestamp(int(msg.get("date") or 0), timezone.utc)
        itens.append(("telegram", f"{chat}:{mid}", _iso(quando), texto))  # message_id não é sorteado como o update_id
    novas = guardar(db_path, itens, agora)
    if maior is not None:
        _gravar_posicoes(db_path, {_OFFSET: maior + 1, _VISTO: int(agora.timestamp())})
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
