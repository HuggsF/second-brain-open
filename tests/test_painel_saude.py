"""Rota /api/saude do painel: só mantenedor, sobre os pulsos e o interruptor de pausa."""
from datetime import datetime, timezone
from unittest import mock

import pytest
from starlette.testclient import TestClient

from config import settings
from core import pausa, pulsos
from core.nucleo import banco
from core.acesso import Identidade

MANTENEDOR = Identidade("mantenedor@exemplo.test", "mantenedor")
COLABORADORA = Identidade("pessoa@exemplo.test", "colaboradora")
AGORA = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def painel(tmp_path):
    from backend import painel_api
    db = tmp_path / "demands.db"
    trocas = [mock.patch.object(settings, "demands_db", db), mock.patch.object(painel_api, "_agora", lambda: AGORA)]
    for t in trocas:
        t.start()
    yield (lambda ident: TestClient(painel_api.criar_app(web_dir=tmp_path / "web", identificador=lambda t: ident))), db
    for t in trocas:
        t.stop()


def test_saude_marca_atrasado(painel):
    cliente, db = painel
    banco.preparar(db)
    servico = next(iter(pulsos.ESPERADOS))
    espera = pulsos.ESPERADOS[servico]
    pulsos.bater(db, servico, AGORA - espera * 3)
    pulsos.registrar_trava(db, servico, AGORA, lenta=True)
    j = cliente(MANTENEDOR).get("/api/saude").json()
    assert [(x["servico"], x["atrasado"]) for x in j["servicos"]] == [(servico, True)]
    assert j["servicos"][0]["ultimo_pulso"]
    assert j["travas_hoje"] == {"bloqueios": 0, "lentas": 1}
    assert j["pausado"] is False
    pausa.pausar(db, "teste", AGORA)
    assert cliente(MANTENEDOR).get("/api/saude").json()["pausado"] is True


def test_saude_colaboradora_403(painel):
    assert painel[0](COLABORADORA).get("/api/saude").status_code == 403
