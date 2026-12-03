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
    depois = datetime.now(timezone.utc) + timedelta(minutes=20)  # lease da instância morta venceu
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
    # o efeito do passo perdido não sai; só o pedido de ok ao mantenedor
    assert [i.efeito for i in Outbox(db).listar()] == ["aviso.telegram"]
    # o mantenedor aprova: o passo roda de novo, a reserva antiga fica como incerta
    agora = datetime.now(timezone.utc) + timedelta(minutes=40)
    motor.responder(db, id, "aprovada", "hugo", agora)
    assert Execucoes(db).tomar("outro", agora, id=id) is not None
    fim = motor.rodar(db, id, "outro", [motor.Passo("preparar", lambda cp: motor.Resultado()),
                                        motor.Passo("pagar", lambda cp: motor.Resultado({"resposta": 1}, 0.01),
                                                    estimativa_usd=0.05),
                                        motor.Passo("fechar", lambda cp: motor.Resultado())], 1.0, agora=lambda: agora)
    assert fim.estado == Estado.CONCLUIDA
    assert Reservas(db).status(f"exec:{id}:pagar") == "liquidada"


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
    assert ex.estado == Estado.AGUARDANDO_APROVACAO and "orçamento" in ex.motivo


def test_passo_que_falha_conta_a_reserva_como_incerta(tmp_path):
    db = tmp_path / "d.db"
    exs = Execucoes(db)
    id = exs.criar("teste", T0)
    exs.tomar("a", T0)

    def quebra(cp):
        raise ValueError("x")
    ex = motor.rodar(db, id, "a", [motor.Passo("p", quebra, estimativa_usd=0.1)], 1.0, agora=lambda: T0)
    assert ex.estado == Estado.FALHOU
    # o erro pode ter vindo depois da chamada paga: conta pelo estimado e libera a chave
    from core.nucleo import banco
    c = banco.conectar(db)
    assert c.execute("SELECT status, real FROM reservas").fetchall() == [("incerta", 0.1)]
    c.close()


def _parada(tmp_path, passos):
    db = tmp_path / "d.db"
    exs = Execucoes(db)
    id = exs.criar("teste", T0, demanda="DEM-9")
    exs.tomar("a", T0)
    return db, id, motor.rodar(db, id, "a", passos, 1.0, agora=lambda: T0)


def test_envio_externo_para_ate_o_ok_e_depois_conclui(tmp_path):
    enviados = []
    passos = [motor.Passo("enviar", lambda cp: enviados.append(1) or motor.Resultado(), pede_aprovacao=True,
                          descricao="mandar o e-mail ao fornecedor")]
    db, id, ex = _parada(tmp_path, passos)
    assert ex.estado == Estado.AGUARDANDO_APROVACAO and enviados == []
    (it,) = Outbox(db).listar()
    assert it.dados["modelo"] == "acao" and it.dados["demanda"] == "DEM-9"
    assert "mandar o e-mail ao fornecedor" in it.dados["titulo"]
    motor.responder(db, id, "aprovada", "hugo", T0)
    Execucoes(db).tomar("b", T0, id=id)
    assert motor.rodar(db, id, "b", passos, 1.0, agora=lambda: T0).estado == Estado.CONCLUIDA
    assert enviados == [1]


def test_recusa_encerra_e_devolve(tmp_path):
    passos = [motor.Passo("caro", lambda cp: motor.Resultado(), estimativa_usd=2.0)]
    db, id, ex = _parada(tmp_path, passos)
    assert motor.responder(db, id, "recusada", "hugo", T0).estado == Estado.RECUSADA
    with pytest.raises(Exception):
        motor.responder(db, id, "aprovada", "hugo", T0)


def test_aprovar_orcamento_libera_o_passo(tmp_path):
    passos = [motor.Passo("caro", lambda cp: motor.Resultado(custo_real=1.5), estimativa_usd=2.0)]
    db, id, ex = _parada(tmp_path, passos)
    motor.responder(db, id, "aprovada", "hugo", T0)
    Execucoes(db).tomar("b", T0, id=id)
    assert motor.rodar(db, id, "b", passos, 1.0, agora=lambda: T0).estado == Estado.CONCLUIDA
    assert Reservas(db).status(f"exec:{id}:caro") == "liquidada"


def test_recusa_depois_de_queda_conta_o_gasto_como_incerto(tmp_path):
    db, chamadas, id, r = _rodar_ate_cair(tmp_path, "depois:pagar")
    agora = datetime.now(timezone.utc) + timedelta(minutes=20)
    Execucoes(db).tomar("novo", agora, id=id)
    motor.rodar(db, id, "novo", [motor.Passo("preparar", lambda cp: motor.Resultado()),
                                 motor.Passo("pagar", lambda cp: motor.Resultado(), estimativa_usd=0.05)],
                1.0, agora=lambda: agora)
    assert motor.responder(db, id, "recusada", "hugo", agora).estado == Estado.RECUSADA
    from core.nucleo import banco
    c = banco.conectar(db)
    assert c.execute("SELECT status, real FROM reservas").fetchall() == [("incerta", 0.05)]
    c.close()


def test_pedido_vencido_expira_a_execucao_e_solta_a_reserva(tmp_path):
    db, chamadas, id, r = _rodar_ate_cair(tmp_path, "depois:pagar")
    agora = datetime.now(timezone.utc) + timedelta(minutes=20)
    Execucoes(db).tomar("novo", agora, id=id)
    motor.rodar(db, id, "novo", [motor.Passo("preparar", lambda cp: motor.Resultado()),
                                 motor.Passo("pagar", lambda cp: motor.Resultado(), estimativa_usd=0.05)],
                1.0, agora=lambda: agora)
    assert motor.expirar_paradas(db, agora) == 0  # o pedido ainda vale
    depois = agora + timedelta(hours=49)
    assert motor.expirar_paradas(db, depois) == 1
    assert Execucoes(db).ler(id).estado == Estado.EXPIRADA
    from core.nucleo import banco, reservas
    c = banco.conectar(db)
    assert reservas.reservado(c) == 0
    c.close()


def test_aprovar_envio_nao_tira_o_teto(tmp_path):
    passos = [motor.Passo("enviar_pago", lambda cp: motor.Resultado(), estimativa_usd=2.0, pede_aprovacao=True)]
    db, id, ex = _parada(tmp_path, passos)
    motor.responder(db, id, "aprovada", "hugo", T0)
    Execucoes(db).tomar("b", T0, id=id)
    ex = motor.rodar(db, id, "b", passos, 1.0, agora=lambda: T0)
    assert ex.estado == Estado.AGUARDANDO_APROVACAO and "orçamento" in ex.motivo


def test_resposta_do_link_e_da_execucao_gravam_juntas(tmp_path):
    from core.confirmacoes import CodigoVencido, Confirmacoes
    passos = [motor.Passo("enviar", lambda cp: motor.Resultado(), pede_aprovacao=True)]
    db, id, ex = _parada(tmp_path, passos)
    aid = Outbox(db).listar()[0].dados["aprovacao_id"]
    cf = Confirmacoes(db)
    codigo = cf.armar(aid, T0)
    Execucoes(db).mudar(id, Estado.EXPIRADA, "sistema", T0)  # a execução saiu por outro caminho
    with pytest.raises(Exception):
        motor.responder(db, id, "aprovada", "hugo", T0, codigo=codigo)
    assert cf.situacao(aid)[0] is None  # a resposta não ficou gravada sozinha
    # e o caminho feliz grava as duas
    (tmp_path / "b").mkdir()
    db2, id2, _ = _parada(tmp_path / "b", passos)
    aid2 = Outbox(db2).listar()[0].dados["aprovacao_id"]
    codigo2 = Confirmacoes(db2).armar(aid2, T0)
    motor.responder(db2, id2, "aprovada", "hugo", T0, codigo=codigo2)
    assert Confirmacoes(db2).situacao(aid2)[0] == "aprovada"
    with pytest.raises(CodigoVencido):
        Confirmacoes(db2).abrir(codigo2, T0)


def _agora_real():
    return datetime.now(timezone.utc)


def test_batida_mantem_o_lease_durante_passo_longo(tmp_path):
    import time
    db, lease = tmp_path / "d.db", timedelta(seconds=3)  # o lease é gravado em segundos
    exs = Execucoes(db)
    id = exs.criar("teste", _agora_real())
    exs.tomar("dono", _agora_real(), lease=lease)
    tomou = []

    def lento(cp):
        time.sleep(4.0)  # mais que um lease inteiro
        tomou.append(Execucoes(db).tomar("outro", _agora_real(), lease=lease, id=id))
        return motor.Resultado({"ok": 1})

    fim = motor.rodar(db, id, "dono", [motor.Passo("p", lento)], 0.0, agora=_agora_real, lease=lease)
    assert tomou == [None]
    assert fim.estado == Estado.CONCLUIDA


def test_renovar_recusa_outro_dono(tmp_path):
    from core.nucleo.execucoes import LeasePerdido
    exs = Execucoes(tmp_path / "d.db")
    id = exs.criar("teste", T0)
    exs.tomar("dono", T0)
    with pytest.raises(LeasePerdido):
        exs.renovar(id, "outro", T0)
    exs.renovar(id, "dono", T0 + timedelta(minutes=1), lease=timedelta(minutes=30))
    assert exs.ler(id).lease_ate.startswith("2026-12-03T12:31")


def test_batida_para_quando_o_passo_levanta(tmp_path):
    import threading
    import time
    db = tmp_path / "d.db"
    exs = Execucoes(db)
    id = exs.criar("teste", _agora_real())
    exs.tomar("dono", _agora_real(), lease=timedelta(seconds=0.3))
    antes = threading.active_count()
    fim = motor.rodar(db, id, "dono", [motor.Passo("p", lambda cp: 1 / 0)], 0.0, agora=_agora_real,
                      lease=timedelta(seconds=0.3))
    time.sleep(0.2)
    assert fim.estado == Estado.FALHOU
    assert threading.active_count() == antes
