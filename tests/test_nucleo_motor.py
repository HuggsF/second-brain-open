"""Portão da Fase 4: o processo cai no meio de uma execução e ela retoma sem repetir a chamada paga nem o efeito.

A queda é real: um subprocesso roda o motor e sai com os._exit no ponto pedido, sem fechar nada.
"""
import subprocess
import sys
import textwrap
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from core.nucleo import motor
from core.nucleo.execucoes import Estado, Execucoes
from core.nucleo.outbox import Outbox
from core.nucleo.reservas import Reservas

RAIZ = Path(__file__).resolve().parents[1]
T0 = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)

PROGRAMA = textwrap.dedent("""
    import os, sys
    from pathlib import Path
    from core.nucleo import motor
    from core.nucleo.execucoes import Execucoes
    from datetime import datetime, timezone
    db, chamadas, cair_em = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
    def pagar(cp):
        with open(chamadas, "a") as f:
            f.write("paga\\n")
        return motor.Resultado({"resposta": 42}, custo_real=0.01,
                               intencoes=[motor.Intencao("aviso", "no_maximo_uma", {"texto": "pronto"})])
    passos = [motor.Passo("preparar", lambda cp: motor.Resultado({"ok": 1})),
              motor.Passo("pagar", pagar, estimativa_usd=0.05),
              motor.Passo("fechar", lambda cp: motor.Resultado({"fim": cp["resposta"]}))]
    def gancho(ponto):
        if ponto == cair_em:
            os._exit(9)
    Execucoes(db).tomar("proc", datetime.now(timezone.utc))
    ex = motor.rodar(db, int(sys.argv[4]), "proc", passos, 1.0, gancho=gancho)
    print(ex.estado.value)
""")


def _rodar_ate_cair(tmp_path, cair_em):
    db, chamadas = tmp_path / "d.db", tmp_path / "chamadas.txt"
    id = Execucoes(db).criar("teste", datetime.now(timezone.utc))
    r = subprocess.run([sys.executable, "-c", PROGRAMA, str(db), str(chamadas), cair_em, str(id)],
                       cwd=RAIZ, capture_output=True, text=True, timeout=60)
    return db, chamadas, id, r


def _retomar(db, id, chamadas):
    contador = []

    def pagar(cp):
        contador.append(1)
        return motor.Resultado({"resposta": 7}, custo_real=0.01)
    passos = [motor.Passo("preparar", lambda cp: motor.Resultado()),
              motor.Passo("pagar", pagar, estimativa_usd=0.05),
              motor.Passo("fechar", lambda cp: motor.Resultado({"fim": cp["resposta"]}))]
    depois = datetime.now(timezone.utc) + timedelta(minutes=10)  # lease da instância morta venceu
    assert Execucoes(db).tomar("novo", depois, id=id) is not None
    ex = motor.rodar(db, id, "novo", passos, 1.0, agora=lambda: depois)
    return ex, contador


def test_queda_depois_do_checkpoint_retoma_sem_repetir(tmp_path):
    db, chamadas, id, r = _rodar_ate_cair(tmp_path, "gravado:pagar")
    assert r.returncode == 9, r.stderr
    ex, contador = _retomar(db, id, chamadas)
    assert ex.estado == Estado.CONCLUIDA
    assert ex.checkpoint["fim"] == 42  # resposta veio do checkpoint, não de nova chamada
    assert contador == [] and chamadas.read_text().count("paga") == 1
    assert len(Outbox(db).listar()) == 1
    assert Reservas(db).status(f"exec:{id}:pagar") == "liquidada"


def test_queda_entre_a_chamada_e_o_checkpoint_para_e_pede_aprovacao(tmp_path):
    db, chamadas, id, r = _rodar_ate_cair(tmp_path, "depois:pagar")
    assert r.returncode == 9, r.stderr
    ex, contador = _retomar(db, id, chamadas)
    assert ex.estado == Estado.AGUARDANDO_APROVACAO
    assert "pode ter acontecido" in ex.motivo
    assert contador == [] and chamadas.read_text().count("paga") == 1
    assert Outbox(db).listar() == []  # o efeito do passo perdido não sai


def test_queda_antes_da_chamada_ainda_assim_nao_repete(tmp_path):
    # reserva gravada, chamada não feita: o motor não sabe distinguir, então para (conservador)
    db, chamadas, id, r = _rodar_ate_cair(tmp_path, "antes:pagar")
    assert r.returncode == 9, r.stderr
    ex, contador = _retomar(db, id, chamadas)
    assert ex.estado == Estado.AGUARDANDO_APROVACAO and contador == []
    assert not chamadas.exists()


def test_sem_queda_conclui(tmp_path):
    db, chamadas, id, r = _rodar_ate_cair(tmp_path, "nunca")
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == "concluida"
    assert Execucoes(db).ler(id).checkpoint["fim"] == 42


def test_orcamento_insuficiente_para(tmp_path):
    db = tmp_path / "d.db"
    exs = Execucoes(db)
    id = exs.criar("teste", T0)
    exs.tomar("a", T0)
    ex = motor.rodar(db, id, "a", [motor.Passo("caro", lambda cp: motor.Resultado(), estimativa_usd=2.0)],
                     1.0, agora=lambda: T0)
    assert ex.estado == Estado.AGUARDANDO_APROVACAO and ex.motivo.startswith("orçamento")


def test_passo_que_falha_devolve_a_reserva(tmp_path):
    db = tmp_path / "d.db"
    exs = Execucoes(db)
    id = exs.criar("teste", T0)
    exs.tomar("a", T0)

    def quebra(cp):
        raise ValueError("x")
    ex = motor.rodar(db, id, "a", [motor.Passo("p", quebra, estimativa_usd=0.1)], 1.0, agora=lambda: T0)
    assert ex.estado == Estado.FALHOU
    assert Reservas(db).status(f"exec:{id}:p") == "devolvida"
