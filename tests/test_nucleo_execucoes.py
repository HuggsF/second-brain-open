from datetime import datetime, timedelta, timezone

import pytest

from core.nucleo import outbox, reservas
from core.nucleo.execucoes import Estado, Execucoes, LeasePerdido, TransicaoInvalida

T0 = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def exs(tmp_path):
    return Execucoes(tmp_path / "d.db")


def test_criar_grava_a_passagem_para_triada(exs):
    id = exs.criar("teste", T0)
    assert exs.ler(id).estado == Estado.TRIADA
    assert exs.transicoes(id) == [("recebida", "triada", "sistema")]


def test_transicao_invalida_nao_grava(exs):
    id = exs.criar("teste", T0)
    with pytest.raises(TransicaoInvalida):
        exs.mudar(id, Estado.CONCLUIDA, "x", T0)
    assert exs.ler(id).estado == Estado.TRIADA
    assert len(exs.transicoes(id)) == 1


def test_terminal_nao_sai(exs):
    id = exs.criar("teste", T0)
    exs.mudar(id, Estado.RECUSADA, "hugo", T0)
    with pytest.raises(TransicaoInvalida):
        exs.mudar(id, Estado.EM_EXECUCAO, "hugo", T0)


def test_tomar_respeita_o_lease(exs):
    id = exs.criar("teste", T0)
    ex = exs.tomar("a", T0)
    assert ex.id == id and ex.estado == Estado.EM_EXECUCAO and ex.dono == "a"
    assert exs.tomar("b", T0 + timedelta(minutes=1)) is None
    tomada = exs.tomar("b", T0 + timedelta(minutes=16))
    assert tomada.dono == "b"
    with pytest.raises(LeasePerdido):
        exs.salvar(id, "a", {"x": 1}, T0 + timedelta(minutes=16))


def test_tomar_filtra_por_tipo(exs):
    exs.criar("outro", T0)
    id = exs.criar("teste", T0)
    assert exs.tomar("a", T0, tipos={"teste"}).id == id


def test_efeito_que_falha_desfaz_checkpoint_e_intencao(exs, tmp_path):
    id = exs.criar("teste", T0)
    exs.tomar("a", T0)

    def efeitos(c):
        outbox.enfileirar(c, "aviso", "k1", "no_maximo_uma", {}, T0, id)
        raise RuntimeError("quebrou no meio")
    with pytest.raises(RuntimeError):
        exs.salvar(id, "a", {"passo": 1}, T0, efeitos=efeitos)
    assert exs.ler(id).checkpoint == {}
    assert outbox.Outbox(tmp_path / "d.db").listar() == []


def test_aguardando_aprovacao_solta_o_lease(exs):
    id = exs.criar("teste", T0)
    exs.tomar("a", T0)
    ex = exs.mudar(id, Estado.AGUARDANDO_APROVACAO, "a", T0, dono="a", motivo="pago")
    assert ex.dono == "" and ex.motivo == "pago"
    assert exs.tomar("b", T0) is None  # parada não é tomada sem aprovação


def test_reserva_nao_passa_do_disponivel(tmp_path):
    from core.nucleo import banco
    banco.preparar(tmp_path / "d.db")
    c = banco.conectar(tmp_path / "d.db")
    with c:
        reservas.reservar(c, "r1", 0.6, 1.0, T0)
        with pytest.raises(reservas.OrcamentoInsuficiente):
            reservas.reservar(c, "r2", 0.5, 1.0, T0)
        assert reservas.liquidar(c, "r1", 0.2, T0) == pytest.approx(0.4)
        reservas.reservar(c, "r2", 0.5, 1.0, T0)
    c.close()


def test_espera_lenta_pela_trava_e_contada(exs, tmp_path):
    from unittest import mock
    from core import pulsos
    id = exs.criar("teste", T0)
    with mock.patch("core.pulsos.time.monotonic", side_effect=[0.0, 0.2, 10.0, 12.0]):
        exs.mudar(id, Estado.EM_EXECUCAO, "x", T0)  # 0,2 s: não conta
        exs.mudar(id, Estado.CONCLUIDA, "x", T0)  # 2 s: conta
    assert pulsos.resumo_travas(tmp_path / "d.db", T0) == (0, 1)
