from datetime import datetime, timezone

from core.nucleo import banco
from core.nucleo.outbox import NaoSaiu, Outbox, TalvezSaiu, enfileirar

T0 = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)


def _com(db, *intencoes):
    ob = Outbox(db)
    c = banco.conectar(db)
    with c:
        for efeito, chave, entrega in intencoes:
            enfileirar(c, efeito, chave, entrega, {"k": chave}, T0)
    c.close()
    return ob


def test_mesma_chave_nao_duplica(tmp_path):
    ob = _com(tmp_path / "d.db", ("aviso", "k", "no_maximo_uma"), ("aviso", "k", "no_maximo_uma"))
    assert len(ob.listar()) == 1


def test_entrega_e_marca(tmp_path):
    ob = _com(tmp_path / "d.db", ("aviso", "k", "no_maximo_uma"))
    vistos = []
    assert ob.entregar({"aviso": lambda it: vistos.append(it.dados)}, T0) == 1
    assert vistos == [{"k": "k"}]
    assert ob.listar()[0].status == "entregue"
    assert ob.entregar({"aviso": lambda it: vistos.append(1)}, T0) == 0


def test_nao_saiu_volta_para_pendente(tmp_path):
    ob = _com(tmp_path / "d.db", ("aviso", "k", "no_maximo_uma"))

    def falha(it):
        raise NaoSaiu("sem rede")
    ob.entregar({"aviso": falha}, T0)
    it = ob.listar()[0]
    assert (it.status, it.tentativas) == ("pendente", 1)


def test_talvez_saiu_conforme_a_entrega(tmp_path):
    ob = _com(tmp_path / "d.db", ("aviso", "a", "no_maximo_uma"), ("web", "b", "pelo_menos_uma"))

    def talvez(it):
        raise TalvezSaiu("timeout de leitura")
    ob.entregar({"aviso": talvez, "web": talvez}, T0)
    assert [i.status for i in ob.listar()] == ["incerto", "pendente"]


def test_queda_durante_a_entrega(tmp_path):
    db = tmp_path / "d.db"
    ob = _com(db, ("aviso", "a", "no_maximo_uma"), ("web", "b", "pelo_menos_uma"))
    c = banco.conectar(db)
    with c:
        c.execute("UPDATE outbox SET status = 'entregando'")
    c.close()
    vistos = []
    ob.entregar({"aviso": lambda it: vistos.append("a"), "web": lambda it: vistos.append("b")}, T0)
    assert vistos == ["b"]
    assert [i.status for i in ob.listar()] == ["incerto", "entregue"]
