"""Toda mudança de fase grava `fase.mudou`, na mesma transação da mudança."""
import json
import sqlite3

import pytest

from core.demand_lifecycle import DemandLifecycleService, InvalidTransitionError, Phase
from tests.test_demand_lifecycle_v2 import TRIAGEM_LEVE


@pytest.fixture
def svc(tmp_path):
    return DemandLifecycleService(db_path=tmp_path / "demands.db")


def _fases(svc):
    c = sqlite3.connect(svc.db_path)
    try:
        return [(q, json.loads(d)) for q, d in c.execute(
            "SELECT quem, dados FROM eventos WHERE tipo = 'fase.mudou' ORDER BY id")]
    finally:
        c.close()


def test_criar_nao_grava(svc):
    svc.create_demand("Nova", source="test")
    assert _fases(svc) == []


def test_transicao_grava_fase_mudou(svc):
    d = svc.create_demand("Nova", source="test")
    svc.update_artefact(d.id, "triagem", dict(TRIAGEM_LEVE))
    svc.transition(d.id, Phase.SPIKE, actor="cli", reason="x")
    assert _fases(svc) == [("cli", {"fase_de": "intake", "fase_para": "spike"})]


def test_bloquear_desbloquear_e_cancelar_gravam(svc):
    d = svc.create_demand("Nova", source="test")
    svc.update_artefact(d.id, "triagem", dict(TRIAGEM_LEVE))
    svc.transition(d.id, Phase.SPIKE, actor="gestor")
    svc.block_demand(d.id, waiting_on="Decisão", actor="gestor")
    svc.unblock_demand(d.id, actor="gestor")
    svc.cancel_demand(d.id, reason="não precisa", actor="gestor")
    assert [x["fase_para"] for _, x in _fases(svc)] == ["spike", "blocked", "spike", "cancelled"]
    assert [x["fase_de"] for _, x in _fases(svc)] == ["intake", "spike", "blocked", "spike"]
    assert {q for q, _ in _fases(svc)} == {"gestor"}


def test_transicao_recusada_nao_grava(svc):
    d = svc.create_demand("Nova", source="test")
    with pytest.raises(InvalidTransitionError):
        svc.transition(d.id, Phase.DONE, actor="cli", reason="x")
    assert _fases(svc) == []
