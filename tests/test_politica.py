"""Política de autonomia: aprova sozinha o que é de baixo risco, grava o motivo e manda o resto ao mantenedor."""
import json
import sqlite3
from datetime import datetime, timezone

import pytest

from core import pausa, politica
from core.demand_lifecycle import Demand, DemandLifecycleService, Phase

AGORA = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)
CRITERIO = {"metrica": "erros 500 por dia", "linha_base": "40", "alvo": "0"}


def _triagem(**extra):
    return {"produto": "portal", "t1": False, "t2": False, "t3": False, "t4": True, "trilha": "leve",
            "aprovada_por": "", "aprovada_em": "", "criterios_de_aceite": ["a tela abre"], **extra}


def _demanda(triagem=None, criterio=CRITERIO):
    artefatos = {"triagem": _triagem() if triagem is None else triagem}
    if criterio is not None:
        artefatos["criterio_sucesso"] = criterio
    return Demand(id="DEM-001", title="t", description="", source="", priority="medium", phase=Phase.INTAKE,
                  artefacts=artefatos)


def _avaliar(demanda=None, **kw):
    args = {"em_andamento": 0, "disponivel_usd": 1.0, "estimativa_usd": 0.5, "pausado": False, **kw}
    return politica.avaliar(demanda or _demanda(), **args)


def _recusa_com(decisao, trecho):
    assert not decisao.aprova
    assert len(decisao.motivos) == 1, decisao.motivos
    assert trecho in decisao.motivos[0]


def test_tudo_valendo_aprova():
    d = _avaliar()
    assert d.aprova
    assert len(d.motivos) == 1 and "todos os critérios" in d.motivos[0]


def test_correcao_direta_tambem_aprova():
    assert _avaliar(_demanda(_triagem(trilha="correcao_direta", criterios_de_aceite=[]))).aprova


@pytest.mark.parametrize("trilha", ["completa", "operacional"])
def test_trilha_fora_recusa(trilha):
    _recusa_com(_avaliar(_demanda(_triagem(trilha=trilha))), "trilha")


def test_pergunta_sem_resposta_recusa():
    _recusa_com(_avaliar(_demanda(_triagem(t2=None))), "t2 sem resposta")


def test_sim_proibido_recusa():
    _recusa_com(_avaliar(_demanda(_triagem(t1=True))), "t1 = SIM")


def test_leve_sem_criterios_de_aceite_recusa():
    _recusa_com(_avaliar(_demanda(_triagem(criterios_de_aceite=[]))), "criterios_de_aceite")


@pytest.mark.parametrize("criterio", [None, {}, "texto", {**CRITERIO, "alvo": ""},
                                      {"metrica": "x", "linha_base": "1"}])
def test_sem_criterio_de_sucesso_medivel_recusa(criterio):
    _recusa_com(_avaliar(_demanda(criterio=criterio)), "critério de sucesso")


def test_toca_producao_recusa():
    _recusa_com(_avaliar(_demanda(_triagem(toca_producao=True))), "produção")


def test_t3_sim_vai_ao_mantenedor_mesmo_rebaixada():
    triagem = _triagem(trilha="correcao_direta", t3=True, rebaixamentos=[{"motivo": "m", "autor": "a"}])
    _recusa_com(_avaliar(_demanda(triagem)), "T3")


def test_mudanca_grande_vai_ao_mantenedor():
    _recusa_com(_avaliar(_demanda(_triagem(trilha="correcao_direta", t4=False))), "T4")


def test_estimativa_acima_do_disponivel_recusa():
    _recusa_com(_avaliar(estimativa_usd=0.6, disponivel_usd=0.5), "estimativa")


def test_sem_saldo_nada_passa():
    _recusa_com(_avaliar(estimativa_usd=0.0, disponivel_usd=0.0), "estimativa")


def test_limite_em_andamento_recusa():
    assert politica.LIMITE_EM_ANDAMENTO == 2
    assert _avaliar(em_andamento=1).aprova
    _recusa_com(_avaliar(em_andamento=2), "em andamento")


def test_pausado_recusa():
    _recusa_com(_avaliar(pausado=True), "pausado")


def test_varios_criterios_dao_varios_motivos():
    d = _avaliar(pausado=True, em_andamento=5)
    assert not d.aprova and len(d.motivos) == 2


# -- aplicar ----------------------------------------------------------------

@pytest.fixture
def svc(tmp_path):
    return DemandLifecycleService(tmp_path / "demands.db")


def _nova(svc, triagem=None, criterio=CRITERIO):
    d = svc.create_demand("t")
    svc.update_artefact(d.id, "triagem", _triagem() if triagem is None else triagem)
    if criterio is not None:
        svc.update_artefact(d.id, "criterio_sucesso", criterio)
    return d.id


def _aplicar(svc, id, **kw):
    args = {"disponivel_usd": 1.0, "estimativa_usd": 0.5, **kw}
    return politica.aplicar(svc, svc.db_path, id, AGORA, **args)


def _linhas(svc, sql):
    c = sqlite3.connect(svc.db_path)
    try:
        return c.execute(sql).fetchall()
    finally:
        c.close()


def test_aplicar_aprova_e_move_para_spike(svc):
    id = _nova(svc)
    assert _aplicar(svc, id).aprova
    d = svc.get_demand(id)
    assert d.phase == Phase.SPIKE
    assert d.artefacts["triagem"]["aprovada_por"] == "politica"
    assert d.artefacts["triagem"]["aprovada_em"] == AGORA.isoformat(timespec="seconds")
    assert d.agent_history[-1]["agent_id"] == "politica"
    assert _linhas(svc, "SELECT demanda, aprova FROM decisoes_politica") == [(id, 1)]
    assert ("politica.decidiu", "politica", json.dumps({"resposta": "aprovada"})) in _linhas(
        svc, "SELECT tipo, quem, dados FROM eventos")
    assert ("fase.mudou",) in _linhas(svc, "SELECT tipo FROM eventos")
    assert politica.pendentes_do_mantenedor(svc.db_path) == []


def test_aplicar_recusa_e_deixa_em_intake(svc):
    id = _nova(svc, _triagem(trilha="completa"))
    d = _aplicar(svc, id)
    assert not d.aprova
    assert svc.get_demand(id).phase == Phase.INTAKE
    assert svc.get_demand(id).artefacts["triagem"]["aprovada_por"] == ""
    assert politica.pendentes_do_mantenedor(svc.db_path) == [(id, d.motivos)]
    assert (json.dumps({"resposta": "recusada"}),) in _linhas(
        svc, "SELECT dados FROM eventos WHERE tipo = 'politica.decidiu'")


def test_aplicar_nao_repete_a_mesma_decisao(svc):
    id = _nova(svc, _triagem(trilha="completa"))
    _aplicar(svc, id)
    _aplicar(svc, id)
    assert len(_linhas(svc, "SELECT id FROM decisoes_politica")) == 1
    assert len(_linhas(svc, "SELECT id FROM eventos WHERE tipo = 'politica.decidiu'")) == 1


def test_aplicar_grava_a_decisao_que_muda(svc):
    id = _nova(svc)
    pausa.pausar(svc.db_path, "telegram", AGORA)
    assert not _aplicar(svc, id).aprova
    pausa.retomar(svc.db_path, "telegram", AGORA)
    assert _aplicar(svc, id).aprova
    assert _linhas(svc, "SELECT aprova FROM decisoes_politica ORDER BY id") == [(0,), (1,)]


def test_aplicar_conta_as_em_andamento(svc):
    for _ in range(2):
        outra = _nova(svc)
        svc.update_artefact(outra, "triagem", {**_triagem(), "aprovada_por": "mantenedor"})
        svc.transition(outra, Phase.SPIKE)
    assert politica.em_andamento(svc) == 2
    d = _aplicar(svc, _nova(svc))
    assert not d.aprova and "em andamento" in d.motivos[0]


def test_aplicar_portao_recusa_desfaz_a_aprovacao(svc):
    svc.set_produtos(["outro"])
    id = _nova(svc)
    d = _aplicar(svc, id)
    assert not d.aprova and "portão" in d.motivos[0]
    assert svc.get_demand(id).phase == Phase.INTAKE
    assert svc.get_demand(id).artefacts["triagem"]["aprovada_por"] == ""


def test_aplicar_so_em_intake(svc):
    id = _nova(svc)
    _aplicar(svc, id)
    with pytest.raises(ValueError):
        _aplicar(svc, id)


def test_aplicar_sem_triagem_recusa_o_uso(svc):
    id = svc.create_demand("t").id
    with pytest.raises(ValueError):
        _aplicar(svc, id)
