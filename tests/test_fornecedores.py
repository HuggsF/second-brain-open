"""Chamados de um fornecedor (o manual) e a ingestão de um chamado como demanda."""
import json
import shutil
import sqlite3
from datetime import date, datetime, timezone
from pathlib import Path
from unittest import mock

import pytest
from starlette.testclient import TestClient

from config import settings
from core import artefatos, ficha, fornecedores, metadados
from core.acesso import Identidade
from core.demand_lifecycle import DemandLifecycleService, Phase
from core.geracao import ligacao

RAIZ = Path(__file__).resolve().parent.parent
MANTENEDOR = Identidade("mantenedor@exemplo.test", "mantenedor")
COLABORADORA = Identidade("pessoa@exemplo.test", "colaboradora")
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


def _t(minuto):
    return datetime(2026, 12, 3, 10, minuto, tzinfo=timezone.utc)


@pytest.fixture
def painel(tmp_path, monkeypatch):
    from backend import painel_api
    monkeypatch.delenv("PAINEL_UDS", raising=False)
    fichas = tmp_path / "fichas"
    shutil.copytree(RAIZ / "fichas" / "_modelos", fichas / "_modelos")
    for slug in ("portal", "interno"):
        ficha.criar(fichas, slug, f"Projeto {slug}", "pequeno", date(2026, 11, 24))
    principal = fichas / "portal" / "ficha.md"
    principal.write_text(principal.read_text(encoding="utf-8").replace("---\n", "---\npapeis: [colaboradora]\n", 1),
                         encoding="utf-8")
    banco = tmp_path / "runtime" / "demands.db"
    trocas = [mock.patch.object(settings, "fichas_dir", fichas), mock.patch.object(settings, "demands_db", banco),
              mock.patch.object(settings, "artefatos_dir", tmp_path / "artefatos"),
              mock.patch.object(ligacao, "caminho_produtos", lambda perfil=None: tmp_path / "perfil" / "produtos.yaml")]
    for t in trocas:
        t.start()

    def cliente(ident):
        return TestClient(painel_api.criar_app(web_dir=tmp_path / "web", identificador=lambda token: ident))

    yield cliente, banco
    for t in trocas:
        t.stop()


def _criar(c, titulo="Impressora parada", projeto="portal"):
    corpo = {"titulo": titulo}
    if projeto:
        corpo["projeto"] = projeto
    return c.post("/api/chamados", json=corpo)


def test_cria_chamado_aberto(painel):
    cliente, banco = painel
    r = _criar(cliente(MANTENEDOR))
    assert r.status_code == 201
    j = r.json()
    assert j["id"] == "CH-001" and j["estado"] == "aberto" and j["fornecedor"] == "manual" and j["projeto"] == "portal"
    assert _criar(cliente(MANTENEDOR)).json()["id"] == "CH-002"
    ev = cliente(MANTENEDOR).get("/api/chamados/CH-001").json()["eventos"]
    assert [e["tipo"] for e in ev] == ["criado"]


def test_transicao_invalida_409(painel):
    cliente, _ = painel
    c = cliente(MANTENEDOR)
    _criar(c)
    assert c.post("/api/chamados/CH-001/estado", json={"estado": "resolvido"}).status_code == 409
    for est in ("em_andamento", "resolvido", "em_andamento", "resolvido", "fechado"):
        assert c.post("/api/chamados/CH-001/estado", json={"estado": est}).status_code == 200
    assert c.post("/api/chamados/CH-001/estado", json={"estado": "aberto"}).status_code == 409
    assert c.post("/api/chamados/CH-001/estado", json={"estado": "nada"}).status_code == 400
    c2 = _criar(c)
    assert c.post(f"/api/chamados/{c2.json()['id']}/estado", json={"estado": "fechado"}).status_code == 200


def test_linha_do_tempo_em_ordem(painel):
    cliente, banco = painel
    c = cliente(MANTENEDOR)
    _criar(c)
    c.post("/api/chamados/CH-001/comentario", json={"texto": "Vou olhar"})
    c.post("/api/chamados/CH-001/estado", json={"estado": "em_andamento"})
    c.post("/api/artefatos", files={"arquivo": ("foto.png", PNG, "application/octet-stream")},
           data={"tipo": "chamado", "alvo": "ch-001"})
    j = c.get("/api/chamados/CH-001").json()
    assert [e["tipo"] for e in j["eventos"]] == ["criado", "comentario", "estado", "artefato"]
    assert j["eventos"][1]["texto"] == "Vou olhar"
    assert [a["nome"] for a in j["artefatos"]] == ["foto.png"]
    assert c.post("/api/chamados/CH-001/comentario", json={"texto": "  "}).status_code == 400


def test_ingerir_cria_demanda_em_intake(painel):
    cliente, banco = painel
    c = cliente(MANTENEDOR)
    _criar(c)
    r = c.post("/api/chamados/CH-001/ingerir", json={})
    assert r.status_code == 200
    did = r.json()["demanda"]
    d = DemandLifecycleService(banco).get_demand(did)
    assert d.phase == Phase.INTAKE and d.title == "Impressora parada" and d.classification["projeto"] == "portal"
    assert metadados.ler(banco, "demanda", did)["origem"] == {"tipo": "fornecedor", "nome": "manual"}
    assert c.get("/api/chamados/CH-001").json()["demanda"] == did


def test_ingerir_duas_vezes_409(painel):
    cliente, banco = painel
    c = cliente(MANTENEDOR)
    _criar(c)
    assert c.post("/api/chamados/CH-001/ingerir", json={}).status_code == 200
    assert c.post("/api/chamados/CH-001/ingerir", json={}).status_code == 409
    assert len(DemandLifecycleService(banco).list_demands(limit=50)) == 1


def test_colaboradora_so_ve_chamado_do_projeto(painel):
    cliente, _ = painel
    m, col = cliente(MANTENEDOR), cliente(COLABORADORA)
    _criar(m, "do portal", "portal")
    _criar(m, "interno", "interno")
    _criar(m, "sem projeto", None)
    assert [x["id"] for x in col.get("/api/chamados").json()["chamados"]] == ["CH-001"]
    assert len(m.get("/api/chamados").json()["chamados"]) == 3
    for ch in ("CH-002", "CH-003", "CH-999"):
        assert col.get(f"/api/chamados/{ch}").status_code == 404
        assert col.post(f"/api/chamados/{ch}/estado", json={"estado": "em_andamento"}).status_code == 404
        assert col.post(f"/api/chamados/{ch}/comentario", json={"texto": "x"}).status_code == 404
        assert col.post(f"/api/chamados/{ch}/ingerir", json={}).status_code == 404
    assert col.get("/api/chamados/CH-001").status_code == 200
    # criar: só em projeto que ela vê, e não sem projeto
    assert _criar(col, "meu", "portal").status_code == 201
    assert _criar(col, "alheio", "interno").status_code == 404
    assert _criar(col, "solto", None).status_code == 404
    assert _criar(m, "projeto inexistente", "nao-existe").status_code == 404
    # anexo em chamado alheio
    r = col.post("/api/artefatos", files={"arquivo": ("f.png", PNG, "x/y")}, data={"tipo": "chamado", "alvo": "CH-002"})
    assert r.status_code == 404


def test_fornecedores_lista_o_manual(painel):
    cliente, _ = painel
    assert cliente(COLABORADORA).get("/api/fornecedores").json() == {"fornecedores": ["manual"]}


def test_fornecedor_manual_protocolo(tmp_path):
    db = tmp_path / "d.db"
    fornecedores.criar(db, "um", "portal", "q", _t(0))
    f = fornecedores.Manual(db)
    assert f.nome == "manual" and [x["id"] for x in f.listar()] == ["CH-001"] and f.ler("CH-001")["titulo"] == "um"
