"""Merge do lote (camada 4, Fase 7): o executor determinístico que aplica o item que o mantenedor aprovou.

Não é ferramenta de agente. Desligado por padrão: só aplica com `HUGGSOS_MERGE_LOTE=1`. Cada item `pronto` do lote
é pedido como uma confirmação (`core.confirmacoes`, com o aviso de link pela outbox, como `cli.py confirmacao
pedir`); "aprovar tudo" é um pedido a mais, só quando todos os itens têm evidência verde. Aprovado, o item passa
por fetch, checkout da principal, merge --no-ff, suíte, push e deploy, parando no primeiro erro. Toca só o item
aprovado; nunca usa --force, nunca reescreve histórico e nunca apaga a branch.
"""
from __future__ import annotations

import os
import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable, Mapping

from core import evidencias
from core.confirmacoes import Confirmacoes
from core.executor_codigo import TIMEOUT_GIT, TIMEOUT_TESTES, rodar
from core.nucleo import banco, outbox
from core.sync_lock import SyncBusy, sync_lock

EFEITO, EFEITO_TUDO = "lote", "lote_tudo"
MAX_RESULTADO = 2000
ESPERA_ADIADO = timedelta(minutes=10)
_ID = re.compile(r"\bDEM-\d+\b")


def ligado(environ: Mapping[str, str] = os.environ) -> bool:
    return environ.get("HUGGSOS_MERGE_LOTE") == "1"


def _iso(t: datetime) -> str:
    return t.isoformat(timespec="seconds")


def _ler(db_path: Path, sql: str, args: tuple = ()) -> list:
    c = banco.conectar(db_path)
    try:
        return c.execute(sql, args).fetchall()
    finally:
        c.close()


def prontos(db_path: Path) -> list[tuple[str, str]]:
    """(demanda, branch) dos itens prontos, na ordem em que ficaram prontos."""
    return [tuple(r) for r in _ler(db_path, "SELECT demanda, branch FROM lote WHERE estado = 'pronto'"
                                            " ORDER BY quando, demanda")]


def verde(db_path: Path, demanda: str) -> bool:
    """O último parecer do portão de DEV da demanda passou."""
    dev = [e for e in evidencias.da_demanda(db_path, demanda) if e["fase"] == "dev"]
    return bool(dev) and dev[-1]["passa"]


def _pedir_um(c, descricao: str, demanda: str, efeito: str, agora: datetime) -> int:
    aid = Confirmacoes.pedir_acao(c, descricao, agora, demanda=demanda, efeito=efeito)
    outbox.enfileirar(c, outbox.AVISO, f"aprovacao:{aid}", "no_maximo_uma",
                      {"aprovacao_id": aid, "modelo": "acao", "demanda": demanda or f"PED-{aid}",
                       "titulo": descricao[:200], "trilha": ""}, agora)
    return aid


def pedir(db_path: Path, agora: datetime) -> dict[str, int]:
    """{demanda: pedido} de cada item pronto, e {"tudo": pedido} se todos estão verdes; numa transação.

    Um item só ganha pedido novo quando o anterior venceu sem resposta: repetir a volta não pede outro.
    """
    itens = prontos(db_path)
    todos_verdes = len(itens) > 1 and all(verde(db_path, d) for d, _ in itens)  # com um item só, o botão dele basta
    pedidos: dict[str, int] = {}
    c = banco.conectar(db_path)
    try:
        with c:
            c.execute("BEGIN IMMEDIATE")
            for demanda, branch in itens:
                linha = c.execute("SELECT id FROM aprovacoes WHERE efeito = ? AND demanda = ?"
                                  " AND (respondida_em IS NOT NULL OR expira > ?) ORDER BY id DESC LIMIT 1",
                                  (EFEITO, demanda, _iso(agora))).fetchone()
                if linha is None:
                    pedidos[demanda] = _pedir_um(c, f"Merge e deploy de {demanda} ({branch})", demanda, EFEITO, agora)
                elif c.execute("SELECT resposta FROM aprovacoes WHERE id = ?", linha).fetchone()[0] is None:
                    pedidos[demanda] = linha[0]
            if todos_verdes:
                descricao = "Merge e deploy de " + ", ".join(d for d, _ in itens)
                linha = c.execute("SELECT id FROM aprovacoes WHERE efeito = ? AND descricao = ?"
                                  " AND respondida_em IS NULL AND expira > ?",
                                  (EFEITO_TUDO, descricao, _iso(agora))).fetchone()
                pedidos["tudo"] = linha[0] if linha else _pedir_um(c, descricao, "", EFEITO_TUDO, agora)
    finally:
        c.close()
    return pedidos


def _aprovado(db_path: Path, demanda: str) -> bool:
    for alvo, efeito, descricao in _ler(db_path, "SELECT demanda, efeito, descricao FROM aprovacoes"
                                                 " WHERE efeito IN (?, ?) AND resposta = 'aprovada'",
                                        (EFEITO, EFEITO_TUDO)):
        if (efeito == EFEITO and alvo == demanda) or (efeito == EFEITO_TUDO and demanda in _ID.findall(descricao)):
            return True
    return False


def _gravar(db_path: Path, demanda: str, estado: str, resultado: str, agora: datetime) -> None:
    c = banco.conectar(db_path)
    try:
        with c:
            c.execute("UPDATE lote SET estado = ?, resultado = ?, quando = ? WHERE demanda = ?",
                      (estado, resultado[-MAX_RESULTADO:], _iso(agora), demanda))
    finally:
        c.close()


def aplicar_aprovado(db_path: Path, demanda_id: str, agora: datetime, *, repo: Path, principal: str,
                     deploy: list[str] | None, comando_testes: list[str]) -> str | None:
    """Aplica um item pronto e aprovado; devolve o estado gravado, ou None se não era para aplicar."""
    item = dict(prontos(db_path)).get(demanda_id)
    if item is None or not _aprovado(db_path, demanda_id):
        return None
    repo, log = Path(repo), []

    def passo(cmd: list[str], timeout: int = TIMEOUT_GIT) -> bool:
        rc, saida = rodar(cmd, repo, timeout)
        log.append(f"$ {' '.join(cmd[:4])}\n{saida.strip()}")
        return rc == 0

    pronta = (passo(["git", "fetch", "origin"]) and passo(["git", "checkout", principal])
              and passo(["git", "merge", "--ff-only", f"origin/{principal}"]))
    # um merge que falhou na suíte antes fica só local: o próximo item não pode empurrá-lo junto
    if pronta and rodar(["git", "rev-list", "--count", f"origin/{principal}..{principal}"],
                        repo, TIMEOUT_GIT)[1].strip() != "0":
        log.append(f"{principal} local tem commits que o origin não tem: nada é aplicado por cima")
        pronta = False
    if not pronta:  # o problema é da principal, não do item: ele segue pronto e a aprovação continua valendo
        _gravar(db_path, demanda_id, "pronto", "adiado: " + "\n".join(log), agora)
        return "adiado"
    estado = "falhou"
    if not passo(["git", "merge", "--no-ff", "--no-edit", item]):
        if passo(["git", "merge", "--abort"]):
            estado = "conflito"
    elif passo(list(comando_testes), TIMEOUT_TESTES) and passo(["git", "push", "origin", principal]):
        estado = "mergeado"
        if deploy:
            estado = "publicado" if passo(list(deploy), TIMEOUT_TESTES) else "deploy_falhou"  # já publicado no origin
    _gravar(db_path, demanda_id, estado, "\n".join(log), agora)
    return estado


def aplicar_tudo(db_path: Path, ids: list[str], agora: datetime, **kw) -> dict[str, str]:
    """Só se cada item está pronto com evidência verde; um por vez, parando no primeiro que não entra."""
    prontos_agora = dict(prontos(db_path))
    if not ids or not all(i in prontos_agora and verde(db_path, i) for i in ids):
        return {}
    feitos: dict[str, str] = {}
    for i in ids:
        estado = aplicar_aprovado(db_path, i, agora, **kw)
        feitos[i] = estado or "não aprovado"
        if estado not in ("mergeado", "publicado"):
            break
    return feitos


def aplicar_aprovadas(db_path: Path, agora: datetime, *, repo: Path, principal: str, deploy: list[str] | None,
                      comando_testes: list[str], relatar: Callable[[str], None] = lambda m: None) -> dict[str, str]:
    """O que `cli.py lote aplicar` roda: cada confirmação respondida de item ainda pronto. Desligado, só registra."""
    if not ligado():
        relatar("merge do lote desligado (HUGGSOS_MERGE_LOTE): nada aplicado")
        return {}
    try:
        with sync_lock(trava(db_path)):
            return _aplicar_aprovadas(db_path, agora, repo=repo, principal=principal, deploy=deploy,
                                      comando_testes=comando_testes)
    except SyncBusy:
        relatar("outro processo aplica o lote agora: nada feito nesta vez")
        return {}


def trava(db_path: Path) -> Path:
    return Path(db_path).parent / "travas" / "lote.lock"


def _aplicar_aprovadas(db_path: Path, agora: datetime, *, repo: Path, principal: str, deploy: list[str] | None,
                       comando_testes: list[str]) -> dict[str, str]:
    kw = {"repo": repo, "principal": principal, "deploy": deploy, "comando_testes": comando_testes}
    feitos: dict[str, str] = {}
    pendentes = set(dict(prontos(db_path)))
    for alvo, efeito, descricao, resposta in _ler(
            db_path, "SELECT demanda, efeito, descricao, resposta FROM aprovacoes WHERE efeito IN (?, ?)"
                     " AND resposta IS NOT NULL ORDER BY id", (EFEITO, EFEITO_TUDO)):
        if efeito == EFEITO and alvo in pendentes:
            if resposta == "aprovada":
                feitos[alvo] = aplicar_aprovado(db_path, alvo, agora, **kw) or "não aplicado"
            else:
                _gravar(db_path, alvo, "recusado", f"pedido {resposta}", agora)
                feitos[alvo] = "recusado"
        elif efeito == EFEITO_TUDO and resposta == "aprovada":
            feitos.update(aplicar_tudo(db_path, [i for i in _ID.findall(descricao) if i not in feitos], agora, **kw))
        pendentes = set(dict(prontos(db_path)))
    return feitos


def pendentes(db_path: Path, agora: datetime | None = None) -> bool:
    """Há resposta esperando aplicação? (o despachante consulta a cada ciclo antes de chamar o `lote aplicar`)

    Com *agora*, o item adiado há menos de ESPERA_ADIADO fica de fora: o despachante não faz fetch a cada ciclo.
    """
    prontos_agora = set(dict(prontos(db_path)))
    if agora is not None:
        prontos_agora -= {d for d, q in _ler(db_path, "SELECT demanda, quando FROM lote WHERE estado = 'pronto'"
                                                      " AND resultado LIKE 'adiado:%'")
                          if agora - datetime.fromisoformat(q) < ESPERA_ADIADO}
    for alvo, efeito, descricao, resposta in _ler(
            db_path, "SELECT demanda, efeito, descricao, resposta FROM aprovacoes WHERE efeito IN (?, ?)"
                     " AND resposta IS NOT NULL", (EFEITO, EFEITO_TUDO)):
        if efeito == EFEITO and alvo in prontos_agora:
            return True
        ids = _ID.findall(descricao)
        if efeito == EFEITO_TUDO and resposta == "aprovada" and ids and set(ids) <= prontos_agora:
            return True
    return False
