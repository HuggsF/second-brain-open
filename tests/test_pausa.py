"""Interruptor de pausa: o mantenedor para tudo; o motor termina o passo em curso e não começa o seguinte."""
import sqlite3
from datetime import datetime, timezone

import pytest

from core import pausa
from core.agente import servico
from core.nucleo import motor
from core.nucleo.execucoes import Estado, Execucoes

AGORA = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def db(tmp_path):
    d = tmp_path / "demands.db"
    Execucoes(d)  # prepara o banco
    return d


def _tipos(db):
    c = sqlite3.connect(db)
    try:
        return [t for (t,) in c.execute("SELECT tipo FROM eventos ORDER BY id")]
    finally:
        c.close()


def test_nunca_pausado(db):
    assert pausa.estado(db) == (False, "", "")
    assert not pausa.pausado(db)


def test_banco_sem_tabela_nao_esta_pausado(tmp_path):
    assert not pausa.pausado(tmp_path / "vazio.db")


def test_pausar_e_retomar(db):
    assert pausa.pausar(db, "telegram", AGORA)
    assert not pausa.pausar(db, "telegram", AGORA)  # já pausado
    assert pausa.estado(db) == (True, AGORA.isoformat(timespec="seconds"), "telegram")
    assert pausa.retomar(db, "telegram", AGORA)
    assert not pausa.retomar(db, "telegram", AGORA)
    assert not pausa.pausado(db)
    assert _tipos(db) == ["sistema.pausado", "sistema.retomado"]


def test_motor_termina_o_passo_e_nao_comeca_o_seguinte(db):
    exs = Execucoes(db)
    id = exs.criar("teste", AGORA)
    exs.tomar("dono", AGORA)

    def primeiro(cp):
        pausa.pausar(db, "teste", AGORA)
        return motor.Resultado({"a": 1})

    def nao_pode_rodar(cp):
        raise AssertionError("rodou pausado")

    fim = motor.rodar(db, id, "dono", [motor.Passo("a", primeiro), motor.Passo("b", nao_pode_rodar)], 0.0,
                      agora=lambda: AGORA)
    assert fim.estado == Estado.EM_EXECUCAO
    assert fim.checkpoint["_feitos"] == ["a"]


def test_agente_nao_toma_execucao_pausado(db):
    id = servico.pedir(db, "x", AGORA)
    pausa.pausar(db, "teste", AGORA)
    assert servico.rodar_uma(db, "dono", lambda o: None, None, agora=lambda: AGORA) is None
    assert Execucoes(db).ler(id).dono == ""


def test_pausado_solta_o_lease_e_retomar_deixa_tomar_na_hora(db):
    exs = Execucoes(db)
    id = exs.criar("teste", AGORA)
    exs.tomar("dono", AGORA)

    def primeiro(cp):
        pausa.pausar(db, "teste", AGORA)
        return motor.Resultado({"a": 1})

    motor.rodar(db, id, "dono", [motor.Passo("a", primeiro), motor.Passo("b", lambda cp: motor.Resultado())], 0.0,
                agora=lambda: AGORA)
    assert exs.ler(id).dono == ""
    pausa.retomar(db, "teste", AGORA)
    assert exs.tomar("outro", AGORA).id == id  # sem esperar o lease vencer


def test_erro_do_banco_nao_vira_despausado(tmp_path, monkeypatch):
    import sqlite3 as s

    class Quebrado:
        def execute(self, *a):
            raise s.OperationalError("disk I/O error")

        def close(self):
            pass

    monkeypatch.setattr(pausa.banco, "conectar", lambda p: Quebrado())
    with pytest.raises(s.OperationalError):
        pausa.pausado(tmp_path / "x.db")
