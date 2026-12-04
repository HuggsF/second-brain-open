"""Filtro por papel no backend do painel: a colaboradora só alcança o que o papel dela vê, mesmo chamando a API."""
import json
import shutil
import sqlite3
from datetime import date
from pathlib import Path
from unittest import mock

import pytest
from starlette.testclient import TestClient

from config import settings
from core import ficha
from core.acesso import Identidade, ve_demanda, ve_projeto
from core.demand_lifecycle import DemandLifecycleService
from core.geracao import ligacao

RAIZ = Path(__file__).resolve().parent.parent
MANTENEDOR = Identidade("mantenedor@exemplo.test", "mantenedor")
COLABORADORA = Identidade("pessoa@exemplo.test", "colaboradora")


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
              mock.patch.object(ligacao, "caminho_produtos", lambda perfil=None: tmp_path / "perfil" / "produtos.yaml")]
    for t in trocas:
        t.start()
    svc = DemandLifecycleService(banco)
    ids = {}
    for nome, projeto in (("portal", "portal"), ("interno", "interno"), ("sem", None)):
        d = svc.create_demand(f"Demanda {nome}", tags=None)
        ids[nome] = d.id
        if projeto:
            with sqlite3.connect(banco) as conn:
                conn.execute("UPDATE demands SET classification = ? WHERE id = ?",
                             (json.dumps({"projeto": projeto}), d.id))

    def cliente(ident):
        return TestClient(painel_api.criar_app(web_dir=tmp_path / "web", identificador=lambda token: ident))

    yield cliente, svc, ids
    for t in trocas:
        t.stop()


@pytest.mark.parametrize("rota", ["/api/nota?caminho=x.md", "/api/estado", "/api/propostas", "/api/recentes",
                                  "/api/execucoes", "/api/confirmacoes/qualquer"])
def test_colaboradora_nao_le_nota_403(painel, rota):
    cliente, _, _ = painel
    r = cliente(COLABORADORA).get(rota)
    assert r.status_code == 403 and r.json() == {"erro": "sem acesso"}


@pytest.mark.parametrize("rota", ["/api/propostas/aprovar", "/api/propostas/recusar", "/api/execucoes/1/responder",
                                  "/api/confirmacoes/qualquer"])
def test_colaboradora_nao_age_em_rota_do_mantenedor_403(painel, rota):
    cliente, _, _ = painel
    r = cliente(COLABORADORA).post(rota, json={"caminho": "x.md", "destino": "x", "resposta": "aprovada"})
    assert r.status_code == 403 and r.json() == {"erro": "sem acesso"}


def test_colaboradora_nao_busca_403(painel):
    from backend import painel_api
    cliente, _, _ = painel
    with mock.patch.object(painel_api, "_buscar", side_effect=AssertionError("não devia buscar")):
        r = cliente(COLABORADORA).get("/api/busca?q=segredo")
    assert r.status_code == 403 and r.json() == {"erro": "sem acesso"}


def test_colaboradora_ve_so_projeto_com_papel(painel):
    cliente, _, ids = painel
    c = cliente(COLABORADORA)
    assert [p["slug"] for p in c.get("/api/projetos").json()["projetos"]] == ["portal"]
    assert c.get("/api/projetos/portal").status_code == 200
    r = c.get("/api/projetos/interno")
    assert r.status_code == 404 and r.json() == {"erro": "ficha não encontrada"}
    cartoes = [x["id"] for fase in c.get("/api/demandas").json()["fases"].values() for x in fase]
    assert cartoes == [ids["portal"]]
    assert c.get("/api/demandas?projeto=interno").json()["fases"] == {k: [] for k in
                                                                       c.get("/api/demandas").json()["fases"]}


def test_colaboradora_demanda_de_projeto_alheio_404(painel):
    cliente, svc, ids = painel
    c = cliente(COLABORADORA)
    for nome in ("interno", "sem"):
        did = ids[nome]
        r = c.get(f"/api/demandas/{did}")
        assert r.status_code == 404 and r.json() == {"erro": "demanda não encontrada"}
        for acao in ("fase", "bloquear", "desbloquear", "cancelar"):
            r = c.post(f"/api/demandas/{did}/{acao}", json={"motivo": "x", "fase": "spike"})
            assert r.status_code == 404 and r.json() == {"erro": "demanda não encontrada"}, (nome, acao)
        assert svc.get_demand(did).phase.value == "intake"
    # demanda inexistente responde igual a demanda alheia
    assert c.get("/api/demandas/DEM-NAO-EXISTE").json() == {"erro": "demanda não encontrada"}


def test_colaboradora_bloqueia_demanda_propria(painel):
    cliente, svc, ids = painel
    with sqlite3.connect(settings.demands_db) as conn:  # bloquear só vale fora da Entrada
        conn.execute("UPDATE demands SET phase = 'spike' WHERE id = ?", (ids["portal"],))
    c = cliente(COLABORADORA)
    assert c.get(f"/api/demandas/{ids['portal']}").status_code == 200
    r = c.post(f"/api/demandas/{ids['portal']}/bloquear", json={"motivo": "esperando a área"})
    assert r.status_code == 200, r.text
    d = svc.get_demand(ids["portal"])
    assert d.phase.value == "blocked"
    assert d.agent_history[-1]["agent_id"] == "painel:colaboradora:pessoa@exemplo.test"


def test_eu_devolve_papel(painel):
    cliente, _, _ = painel
    assert cliente(COLABORADORA).get("/api/eu").json() == {"email": "pessoa@exemplo.test", "papel": "colaboradora"}
    assert cliente(MANTENEDOR).get("/api/eu").json() == {"email": "mantenedor@exemplo.test", "papel": "mantenedor"}


def test_mantenedor_ve_tudo(painel):
    cliente, _, ids = painel
    c = cliente(MANTENEDOR)
    assert [p["slug"] for p in c.get("/api/projetos").json()["projetos"]] == ["interno", "portal"]
    assert c.get("/api/projetos/interno").status_code == 200
    cartoes = {x["id"] for fase in c.get("/api/demandas").json()["fases"].values() for x in fase}
    assert cartoes == set(ids.values())
    for did in ids.values():
        assert c.get(f"/api/demandas/{did}").status_code == 200
    for rota in ("/api/estado", "/api/propostas", "/api/recentes", "/api/execucoes"):
        assert c.get(rota).status_code == 200, rota


def test_regras_de_visibilidade():
    assert ve_projeto(MANTENEDOR, {}) is True
    assert ve_projeto(COLABORADORA, {}) is False
    assert ve_projeto(COLABORADORA, {"papeis": ["colaboradora"]}) is True
    assert ve_projeto(COLABORADORA, {"papeis": "colaboradora"}) is False  # só lista vale
    assert ve_demanda(MANTENEDOR, None) is True
    assert ve_demanda(COLABORADORA, None) is False
    assert ve_demanda(COLABORADORA, "portal", {"papeis": ["colaboradora"]}) is True
    assert ve_demanda(COLABORADORA, "portal", None) is False  # projeto sem ficha


def test_toda_rota_api_tem_papel_declarado():
    """Rota /api nova sem decisão de papel quebra aqui: ou é só do mantenedor, ou está na lista dos dois papéis."""
    from backend import painel_api
    soltas = []
    for rota in painel_api.criar_app().routes:
        caminho = getattr(rota, "path", "")
        if caminho != "/api" and not caminho.startswith("/api/"):
            continue
        if getattr(rota.endpoint, "papeis", None) == ("mantenedor",):
            assert caminho not in painel_api.ROTAS_DOS_DOIS_PAPEIS, caminho
        elif caminho not in painel_api.ROTAS_DOS_DOIS_PAPEIS:
            soltas.append(caminho)
    assert soltas == []


def test_acesso_nao_carrega_starlette():
    import subprocess
    import sys
    codigo = "import sys, core.acesso; print(any(m.startswith('starlette') for m in sys.modules))"
    saida = subprocess.run([sys.executable, "-c", codigo], cwd=RAIZ, capture_output=True, text=True, check=True)
    assert saida.stdout.strip() == "False"
