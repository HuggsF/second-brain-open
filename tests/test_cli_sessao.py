import json

import pytest
from click.testing import CliRunner

import cli as cli_mod
from core.sessoes_claude import cliente


@pytest.fixture(autouse=True)
def _com_af_unix(monkeypatch):
    # no Windows o socket Unix pode faltar; `pedir` é falso nestes testes
    monkeypatch.setattr(cli_mod.socket, "AF_UNIX", 1, raising=False)


def _falso(monkeypatch, respostas, capturado=None):
    def pedir(caminho, pedido):
        if capturado is not None:
            capturado.append((caminho, pedido))
        yield from respostas
    monkeypatch.setattr(cliente, "pedir", pedir)


def _rodar(*args):
    return CliRunner().invoke(cli_mod.cli, ["sessao", *args])


def test_enviar_imprime_texto_e_sai_0(monkeypatch):
    pedidos = []
    _falso(monkeypatch, [
        {"tipo": "texto", "dados": {"texto": "olá mundo"}, "session_id": "s1", "final": False},
        {"tipo": "fim", "dados": {"custo_usd": 0.0123, "turnos": 2}, "session_id": "s1", "final": True},
        {"fim": True},
    ], pedidos)
    r = _rodar("enviar", "s1", "oi")
    assert r.exit_code == 0
    assert "olá mundo" in r.output
    assert "2 turnos" in r.output and "0.0123" in r.output
    assert pedidos[0][1] == {"pedido": "mensagem", "sessao": "s1", "texto": "oi"}


def test_abrir_imprime_id(monkeypatch):
    pedidos = []
    _falso(monkeypatch, [{"sessao": "abc"}, {"fim": True}], pedidos)
    r = _rodar("abrir")
    assert r.exit_code == 0 and r.output.strip() == "abc"
    assert pedidos[0][1] == {"pedido": "abrir", "projeto": "huggsos", "base": "main"}


def test_erro_da_sessao_sai_1(monkeypatch):
    _falso(monkeypatch, [
        {"tipo": "erro", "dados": {"erro": "ProcessoFalhou: saiu com 137"}, "session_id": "s1", "final": True},
        {"fim": True},
    ])
    r = _rodar("enviar", "s1", "oi")
    assert r.exit_code == 1 and "saiu com 137" in r.output


def test_fim_com_is_error_sai_1(monkeypatch):
    _falso(monkeypatch, [
        {"tipo": "fim", "dados": {"is_error": True, "resultado": "falhou feio", "turnos": 1, "custo_usd": 0},
         "session_id": "s1", "final": True},
        {"fim": True},
    ])
    r = _rodar("enviar", "s1", "oi")
    assert r.exit_code == 1 and "falhou feio" in r.output


def test_limite_uso_seguido_de_erro_sai_3(monkeypatch):
    # o limite é a causa: vale o 3, para quem chama saber que deve esperar a volta
    _falso(monkeypatch, [
        {"tipo": "limite_uso", "dados": {"volta": "2026-12-04T15:45:00+00:00"}, "session_id": "s1", "final": True},
        {"tipo": "erro", "dados": {"erro": "o processo terminou sem resultado"}, "session_id": "s1", "final": True},
        {"fim": True},
    ])
    r = _rodar("enviar", "s1", "oi")
    assert r.exit_code == 3 and "2026-12-04T15:45:00+00:00" in r.output


def test_eventos_so_imprime_as_linhas(monkeypatch):
    gravados = [
        {"id": 1, "tipo": "limite_uso", "quando": "q", "dados": {"volta": "x"}},
        {"id": 2, "tipo": "erro", "quando": "q", "dados": {"erro": "e"}},
        {"id": 3, "tipo": "fim", "quando": "q", "dados": {"turnos": 2, "custo_usd": 1, "is_error": True}},
    ]
    _falso(monkeypatch, [*gravados, {"fim": True}])
    r = _rodar("eventos", "s1")
    assert r.exit_code == 0
    assert [json.loads(l) for l in r.output.splitlines()] == gravados


def test_ajuda_do_interromper_fala_em_liberar_e_parar_o_conteiner():
    r = _rodar("interromper", "--help")
    assert "contêiner" in r.output and "interrompe a mensagem em curso" not in r.output.lower()


def test_eventos_imprime_json_com_desde(monkeypatch):
    pedidos = []
    ev = {"tipo": "texto", "dados": {"texto": "x"}, "session_id": "s1", "final": False}
    _falso(monkeypatch, [ev, {"fim": True}], pedidos)
    r = _rodar("eventos", "s1", "--desde", "3")
    assert r.exit_code == 0 and json.loads(r.output.strip()) == ev
    assert pedidos[0][1] == {"pedido": "eventos", "sessao": "s1", "desde": 3}


def test_interromper(monkeypatch):
    pedidos = []
    _falso(monkeypatch, [{"fim": True}], pedidos)
    assert _rodar("interromper", "s1").exit_code == 0
    assert pedidos[0][1] == {"pedido": "interromper", "sessao": "s1"}


def test_ocupado_sai_2(monkeypatch):
    _falso(monkeypatch, [{"erro": "ocupado"}])
    r = _rodar("enviar", "s1", "oi")
    assert r.exit_code == 2 and "ocupada" in r.output


def test_limite_uso_sai_3_e_mostra_a_volta(monkeypatch):
    _falso(monkeypatch, [
        {"tipo": "limite_uso", "dados": {"volta": "17h"}, "session_id": "s1", "final": True},
        {"fim": True},
    ])
    r = _rodar("enviar", "s1", "oi")
    assert r.exit_code == 3 and "17h" in r.output


@pytest.mark.parametrize("codigo", ["inexistente", "sem_token", "pedido_invalido", "projeto_desconhecido", "interno"])
def test_erros_saem_1(monkeypatch, codigo):
    _falso(monkeypatch, [{"erro": codigo}])
    r = _rodar("interromper", "s1")
    assert r.exit_code == 1 and r.output.strip()


def test_resposta_incompleta_sai_1(monkeypatch):
    def pedir(caminho, pedido):
        raise cliente.RespostaIncompleta("x")
        yield
    monkeypatch.setattr(cliente, "pedir", pedir)
    assert _rodar("abrir").exit_code == 1


def test_sem_lancador_mensagem_clara(monkeypatch, tmp_path):
    monkeypatch.setenv("HUGGSOS_LANCADOR_SOCK", str(tmp_path / "nao-existe.sock"))
    r = _rodar("abrir")
    assert r.exit_code == 1 and "lançador não está rodando" in r.output


def test_sem_af_unix_diz_que_lancador_nao_roda(monkeypatch):
    monkeypatch.delattr(cli_mod.socket, "AF_UNIX", raising=False)
    r = _rodar("abrir")
    assert r.exit_code == 1 and "lançador não está rodando" in r.output


def test_attribute_error_de_bug_nao_vira_lancador_parado(monkeypatch):
    def pedir(caminho, pedido):
        raise AttributeError("bug")
        yield
    monkeypatch.setattr(cliente, "pedir", pedir)
    r = _rodar("abrir")
    assert "lançador não está rodando" not in r.output
    assert r.exit_code != 0 and isinstance(r.exception, AttributeError)


def test_evento_malformado_e_ignorado_no_enviar(monkeypatch):
    _falso(monkeypatch, [
        {"tipo": "texto", "dados": None},
        {"tipo": "limite_uso", "dados": None},
        {"tipo": "texto", "dados": {"texto": "ok"}},
        {"fim": True},
    ])
    r = _rodar("enviar", "s1", "oi")
    assert "ok" in r.output and r.exit_code == 0


def test_lancador_sem_token_sai_1(monkeypatch, tmp_path):
    from core.sessoes_claude import lancador
    monkeypatch.delenv("CREDENTIALS_DIRECTORY", raising=False)
    servido = []
    monkeypatch.setattr(lancador, "servir", lambda *a: servido.append(a))
    r = _rodar("lancador", "--banco", str(tmp_path / "s.db"), "--raiz", str(tmp_path))
    assert r.exit_code == 1 and "token" in r.output and not servido
    monkeypatch.setenv("CREDENTIALS_DIRECTORY", str(tmp_path))  # credencial do systemd ausente
    r = _rodar("lancador", "--banco", str(tmp_path / "s.db"), "--raiz", str(tmp_path))
    assert r.exit_code == 1 and "claude-token" in r.output and not servido


def test_lancador_le_a_credencial_do_systemd_e_serve(monkeypatch, tmp_path):
    from core.sessoes_claude import lancador
    (tmp_path / "claude-token").write_text("valor-falso\n", encoding="utf-8")
    monkeypatch.setenv("CREDENTIALS_DIRECTORY", str(tmp_path))
    monkeypatch.setenv("HUGGSOS_REPO", str(tmp_path))
    servido = []
    monkeypatch.setattr(lancador, "servir", lambda caminho, servico: servido.append((caminho, servico)))
    r = _rodar("lancador", "--banco", str(tmp_path / "s.db"), "--raiz", str(tmp_path), "--socket", str(tmp_path / "l.sock"))
    assert r.exit_code == 0, r.output
    assert servido[0][0] == tmp_path / "l.sock" and servido[0][1].db_path == tmp_path / "s.db"
    assert "valor-falso" not in r.output


@pytest.mark.parametrize("dados", [{}, {"volta": None}])
def test_limite_uso_sem_volta_sai_3(monkeypatch, dados):
    _falso(monkeypatch, [{"tipo": "limite_uso", "dados": dados, "session_id": "s1", "final": True}, {"fim": True}])
    r = _rodar("enviar", "s1", "oi")
    assert r.exit_code == 3 and "Limite de uso atingido" in r.output
