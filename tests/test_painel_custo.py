"""Rotas /api/custo e /api/saude do painel (só mantenedor) e o teto do chat por papel."""
import uuid
from datetime import datetime, timedelta, timezone
from unittest import mock

import pytest
from starlette.testclient import TestClient

from config import settings
from core.cost import CostRecord
from core.acesso import Identidade
from core.budget import BudgetConfig, BudgetTracker, restante_do_papel
from core.nucleo import banco
from core.nucleo.execucoes import Execucoes


def _gasto_do_papel(db, papel, usd, agora=None):
    """Gasto do papel como a produção grava: `BudgetTracker.record` com `sender="papel:<papel>"`."""
    t = BudgetTracker(db, BudgetConfig())
    t.record(CostRecord(model="m", tier="cloud", tokens_in=0, tokens_out=0, ms=0, paid_equivalent_usd=usd,
                        actual_usd=usd), envelope_id=uuid.uuid4().hex, sender=f"papel:{papel}",
             ts=agora.isoformat() if agora else None)
    t.close()


MANTENEDOR = Identidade("mantenedor@exemplo.test", "mantenedor")
COLABORADORA = Identidade("pessoa@exemplo.test", "colaboradora")
AGORA = datetime.now(timezone.utc)  # o BudgetTracker.status() e history() leem o relógio real


@pytest.fixture
def painel(tmp_path):
    from backend import painel_api
    db = tmp_path / "demands.db"
    cost = tmp_path / "budget.db"
    tracker = BudgetTracker(cost, BudgetConfig(daily_usd=1.0, monthly_usd=10.0))
    exs = Execucoes(db)
    eid = exs.criar("react", AGORA, demanda="D-1", checkpoint={})
    agora_iso = AGORA.strftime("%Y-%m-%dT%H:%M:%S")
    c = banco.conectar(db)
    c.execute("INSERT INTO reservas (execucao_id, chave, estimado, real, status, criada, atualizada)"
              " VALUES (?, 'k1', 0.2, 0.1, 'liquidada', ?, ?)", (eid, agora_iso, agora_iso))
    c.commit()
    c.close()
    trocas = [mock.patch.object(settings, "demands_db", db),
              mock.patch.object(painel_api, "_orcamento", lambda: tracker),
              mock.patch.object(painel_api, "_agora", lambda: AGORA)]
    for t in trocas:
        t.start()
    tracker.record(CostRecord(model="m", tier="cloud", tokens_in=1, tokens_out=1, ms=1, paid_equivalent_usd=0.3,
                              provider="p", actual_usd=0.3), envelope_id="e1", ts=AGORA.isoformat())
    yield lambda ident: TestClient(painel_api.criar_app(web_dir=tmp_path / "web", identificador=lambda t: ident)), db
    for t in trocas:
        t.stop()
    tracker.close()


def test_custo_formato(painel):
    cliente, _ = painel
    r = cliente(MANTENEDOR).get("/api/custo")
    assert r.status_code == 200
    j = r.json()
    assert j["estado"] == "normal"
    assert j["dia"] == {"gasto": 0.3, "limite": 1.0, "restante": 0.7}
    assert j["mes"]["limite"] == 10.0
    assert j["por_demanda"] == [{"demanda": "D-1", "gasto": 0.1, "teto": 0.5}]
    assert j["por_agente"] == [{"agente": "react", "gasto": 0.1, "teto": 0.25}]
    assert len(j["historico"]) == 30
    assert j["historico"][-1] == {"dia": AGORA.strftime("%Y-%m-%d"), "gasto": 0.3}
    assert j["historico"][0]["gasto"] == 0


def test_custo_colaboradora_403(painel):
    assert painel[0](COLABORADORA).get("/api/custo").status_code == 403


def test_teto_da_colaboradora_padrao_zero(tmp_path):
    db = tmp_path / "b.db"
    cfg = BudgetConfig()
    assert cfg.colaboradora_dia_usd == 0.0
    assert restante_do_papel(db, cfg, "colaboradora", AGORA) == 0.0
    assert restante_do_papel(db, cfg, "mantenedor", AGORA) is None
    with pytest.raises(ValueError):
        BudgetConfig(colaboradora_dia_usd=-1)


def test_gasto_do_papel_desconta_so_do_dia(tmp_path):
    db = tmp_path / "b.db"
    cfg = BudgetConfig(colaboradora_dia_usd=0.10)
    _gasto_do_papel(db, "colaboradora", 0.04, AGORA)
    _gasto_do_papel(db, "colaboradora", 0.50, AGORA - timedelta(days=1))
    assert restante_do_papel(db, cfg, "colaboradora", AGORA) == pytest.approx(0.06)
    _gasto_do_papel(db, "colaboradora", 0.20, AGORA)
    assert restante_do_papel(db, cfg, "colaboradora", AGORA) == 0.0
