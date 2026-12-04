"""Rotas /api/atuando e /api/pendencias: só o que está no banco; a colaboradora só recebe itens dos projetos dela."""
import sqlite3
from datetime import datetime, timezone
from unittest import mock

import pytest

from config import settings
from core import inbox, orquestrador
from core.confirmacoes import Confirmacoes
from core.nucleo import banco
from core.nucleo.execucoes import Estado, Execucoes
from tests.test_painel_papeis import COLABORADORA, MANTENEDOR, painel  # noqa: F401

AGORA = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def vault(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "vault_dir", tmp_path / "vault")
    return tmp_path / "vault"


def _db():
    return settings.demands_db


def _aguardando(demanda: str, objetivo: str = "gerar relatório") -> int:
    ex = Execucoes(_db())
    id = ex.criar("agente_x", AGORA, demanda=demanda, checkpoint={"objetivo": objetivo})
    assert ex.tomar("dono-a", AGORA, id=id)
    with sqlite3.connect(_db()) as c:
        c.execute("UPDATE execucoes SET estado = ? WHERE id = ?", (Estado.AGUARDANDO_APROVACAO.value, id))
    return id


def test_atuando_so_dados_reais(painel):  # noqa: F811
    cliente, _, ids = painel
    vazio = cliente(MANTENEDOR).get("/api/atuando").json()
    assert vazio == {"donos": [], "esperando": []}
    ex = Execucoes(_db())
    for _ in range(2):
        assert ex.tomar("dono-a", AGORA, id=ex.criar("t", AGORA, demanda=ids["portal"]))
    ex.criar("t", AGORA, demanda=ids["portal"])  # triada sem dono: ninguém atua
    _aguardando(ids["portal"])  # parada esperando humano: não está atuando
    orquestrador._esperar(_db(), ids["portal"], "dono desligado", AGORA)
    with sqlite3.connect(_db()) as c:  # esperando() só lista demanda em spike ou spec
        c.execute("UPDATE demands SET phase = 'spike' WHERE id = ?", (ids["portal"],))
    j = cliente(MANTENEDOR).get("/api/atuando").json()
    assert [(d["dono"], d["execucoes_ativas"]) for d in j["donos"]] == [("dono-a", 2)]
    assert j["donos"][0]["ultima"] == AGORA.isoformat(timespec="seconds")
    esperando = {e["demanda"]: e for e in j["esperando"]}
    assert set(esperando) == {ids["portal"]}
    assert esperando[ids["portal"]] == {"demanda": ids["portal"], "motivo": "dono desligado",
                                        "desde": AGORA.isoformat(timespec="seconds")}
    assert cliente(COLABORADORA).get("/api/atuando").status_code == 403


def test_pendencias_do_mantenedor(painel, vault):  # noqa: F811
    cliente, _, ids = painel
    inbox.propor(settings.vault_dir, "teste", "Ideia solta", "corpo", agora=AGORA)
    eid = _aguardando(ids["portal"])
    conf = Confirmacoes(_db())
    with conf._conectar() as c:
        Confirmacoes.pedir_acao(c, "enviar aviso", AGORA, demanda=ids["interno"])
    with mock.patch("backend.painel_api._agora", lambda: AGORA):
        j = cliente(MANTENEDOR).get("/api/pendencias").json()
    por_tipo = {p["tipo"]: p for p in j["pendencias"]}
    assert set(por_tipo) == {"proposta", "execucao", "aprovacao"}
    assert por_tipo["proposta"]["link"] == "/caixa" and por_tipo["proposta"]["titulo"] == "Ideia solta"
    assert por_tipo["execucao"]["id"] == str(eid) and por_tipo["execucao"]["link"] == "/execucoes"
    assert por_tipo["aprovacao"]["link"] == f"/demandas/{ids['interno']}"
    assert "codigo_hash" not in str(j)
    for p in j["pendencias"]:
        assert set(p) == {"tipo", "id", "titulo", "desde", "link"}


def test_pendencias_da_colaboradora_filtradas(painel, vault):  # noqa: F811
    cliente, _, ids = painel
    inbox.propor(settings.vault_dir, "teste", "Só do mantenedor", "corpo", agora=AGORA)
    for demanda in (ids["interno"], ids["sem"], ids["portal"]):  # inclusive o projeto dela: agente é do mantenedor
        _aguardando(demanda)
        with Confirmacoes(_db())._conectar() as c:
            Confirmacoes.pedir_acao(c, "enviar aviso", AGORA, demanda=demanda)
    with mock.patch("backend.painel_api._agora", lambda: AGORA):
        assert cliente(COLABORADORA).get("/api/pendencias").json() == {"pendencias": []}
        assert cliente(MANTENEDOR).get("/api/pendencias").json()["pendencias"]


def test_pendencias_sem_duplicar_execucao_com_aprovacao(painel, vault):  # noqa: F811
    cliente, _, ids = painel
    eid = _aguardando(ids["portal"])
    outra = _aguardando(ids["interno"])
    with Confirmacoes(_db())._conectar() as c:
        Confirmacoes.pedir_acao(c, "passo pago", AGORA, execucao_id=eid, demanda=ids["portal"])
    with mock.patch("backend.painel_api._agora", lambda: AGORA):
        j = cliente(MANTENEDOR).get("/api/pendencias").json()
    assert sorted((p["tipo"], p["titulo"]) for p in j["pendencias"]) == [
        ("aprovacao", "passo pago"), ("execucao", "gerar relatório")]
    assert [p["id"] for p in j["pendencias"] if p["tipo"] == "execucao"] == [str(outra)]


def test_pendencias_checkpoint_malformado_nao_derruba(painel, vault):  # noqa: F811
    cliente, _, ids = painel
    eid = _aguardando(ids["portal"])
    with sqlite3.connect(_db()) as c:
        c.execute("UPDATE execucoes SET checkpoint = 'não é json' WHERE id = ?", (eid,))
    r = cliente(MANTENEDOR).get("/api/pendencias")
    assert r.status_code == 200
    assert [(p["id"], p["titulo"]) for p in r.json()["pendencias"]] == [(str(eid), f"execução {eid}")]
