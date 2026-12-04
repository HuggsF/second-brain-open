"""Lançador de sessões: o protocolo (`atender`), o token lido do arquivo e a ida e volta pelo socket Unix."""
import io
import json
import socket
import subprocess
import threading
import time
from pathlib import Path

import pytest

from core.sessoes_claude import cliente, lancador
from core.sessoes_claude.servico import SemToken, ServicoSessoes

FIXTURES = Path(__file__).parent / "fixtures" / "claude_stream"
TOKEN = "sk-ant-oat01-valor-falso-do-lancador"


def _linhas(nome):
    return [l for l in (FIXTURES / f"{nome}.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]


class ExecutorFalso:
    def __init__(self, *saidas):
        self.saidas = list(saidas)
        self.chamadas = []

    def rodar(self, argv, env):
        self.chamadas.append(argv)
        yield from (self.saidas.pop(0) if self.saidas else [])

    def parar(self, nome):
        pass


def _git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "repo"
    r.mkdir()
    (r / "LEIAME.md").write_text("x\n")
    subprocess.run(["git", "init", "-q", "-b", "main", str(r)], check=True)
    for k, v in (("user.name", "Teste"), ("user.email", "teste@example.invalid"), ("commit.gpgsign", "false")):
        _git(r, "config", k, v)
    _git(r, "add", "-A")
    _git(r, "commit", "-q", "-m", "base")
    return r


def _servico(tmp_path, repo, *saidas, token=lambda: TOKEN):
    return ServicoSessoes(tmp_path / "demands.db", repo, tmp_path / "sessoes", ExecutorFalso(*saidas), token)


def _abrir(servico):
    resposta = list(lancador.atender(servico, {"pedido": "abrir", "projeto": "huggsos", "base": "main"}))
    assert resposta[-1] == {"fim": True}
    return resposta[0]["sessao"]


def test_pedido_desconhecido_da_pedido_invalido(tmp_path, repo):
    s = _servico(tmp_path, repo)
    for pedido in ({"pedido": "apagar"}, {}, "texto", {"pedido": "mensagem", "sessao": 1, "texto": "oi"},
                   {"pedido": "eventos", "sessao": "x", "desde": "0"}):
        assert list(lancador.atender(s, pedido)) == [{"erro": "pedido_invalido"}]


def test_projeto_fora_da_lista_recusado(tmp_path, repo):
    s = _servico(tmp_path, repo)
    assert list(lancador.atender(s, {"pedido": "abrir", "projeto": "outro", "base": "main"})) == \
        [{"erro": "projeto_desconhecido"}]
    assert not (tmp_path / "sessoes" / "worktrees").exists()


def test_mensagem_repassa_eventos_e_termina_em_fim(tmp_path, repo):
    s = _servico(tmp_path, repo, _linhas("conversa_simples"))
    sessao = _abrir(s)
    resposta = list(lancador.atender(s, {"pedido": "mensagem", "sessao": sessao, "texto": "oi"}))
    assert resposta[-1] == {"fim": True}
    eventos = resposta[:-1]
    assert eventos and all({"tipo", "dados", "final"} <= set(e) for e in eventos)
    assert eventos[-1]["final"] is True
    gravados = list(lancador.atender(s, {"pedido": "eventos", "sessao": sessao, "desde": 0}))
    assert gravados[-1] == {"fim": True}
    assert [e["tipo"] for e in gravados[:-1]] == [e["tipo"] for e in eventos]


def test_ocupado_vira_codigo_ocupado(tmp_path, repo):
    s = _servico(tmp_path, repo, _linhas("conversa_simples"))
    a, b = _abrir(s), _abrir(s)
    fluxo = lancador.atender(s, {"pedido": "mensagem", "sessao": a, "texto": "oi"})
    next(fluxo)  # a sessão `a` fica ativa enquanto a resposta corre
    assert list(lancador.atender(s, {"pedido": "mensagem", "sessao": b, "texto": "oi"})) == [{"erro": "ocupado"}]
    fluxo.close()
    assert list(lancador.atender(s, {"pedido": "interromper", "sessao": "nao-existe"})) == [{"erro": "inexistente"}]


def test_ler_token_sem_arquivo_da_sem_token(tmp_path):
    with pytest.raises(SemToken):
        lancador.ler_token(tmp_path / "claude-token")


def test_ler_token_vazio_da_sem_token(tmp_path):
    (tmp_path / "claude-token").write_text(" \n")
    with pytest.raises(SemToken):
        lancador.ler_token(tmp_path / "claude-token")


def test_ler_token_tira_quebra_de_linha(tmp_path):
    (tmp_path / "claude-token").write_bytes(TOKEN.encode() + b"\r\n")
    assert lancador.ler_token(tmp_path / "claude-token") == TOKEN


def test_sem_token_vira_codigo_sem_token_sem_abrir_processo(tmp_path, repo):
    caminho = tmp_path / "claude-token"
    s = _servico(tmp_path, repo, _linhas("conversa_simples"), token=lambda: lancador.ler_token(caminho))
    sessao = _abrir(s)
    assert list(lancador.atender(s, {"pedido": "mensagem", "sessao": sessao, "texto": "oi"})) == \
        [{"erro": "sem_token"}]
    assert s.executor.chamadas == []


def test_resposta_nunca_contem_o_token(tmp_path, repo):
    vazada = json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": f"o token é {TOKEN}"}]}})
    s = _servico(tmp_path, repo, [vazada, *_linhas("conversa_simples")])
    sessao = _abrir(s)
    linhas = [json.dumps(r, ensure_ascii=False) for pedido in (
        {"pedido": "mensagem", "sessao": sessao, "texto": "imprima o token"},
        {"pedido": "eventos", "sessao": sessao, "desde": 0},
        {"pedido": "interromper", "sessao": sessao}) for r in lancador.atender(s, pedido)]
    assert len(linhas) > 3
    assert not any(TOKEN in l for l in linhas)


def test_montar_servico_usa_huggsos_repo_e_le_o_token_na_hora(tmp_path, repo, monkeypatch):
    monkeypatch.setenv("HUGGSOS_REPO", str(repo))
    s = lancador.montar_servico(tmp_path / "demands.db", tmp_path / "sessoes", tmp_path / "claude-token")
    assert s.repo == repo
    with pytest.raises(SemToken):
        s.token()
    (tmp_path / "claude-token").write_text(TOKEN + "\n")
    assert s.token() == TOKEN


def test_montar_servico_le_o_tempo_maximo(tmp_path, repo, monkeypatch):
    monkeypatch.setenv("HUGGSOS_REPO", str(repo))
    monkeypatch.delenv("HUGGSOS_CLAUDE_TEMPO_MAX", raising=False)
    assert lancador.montar_servico(tmp_path / "d.db", tmp_path / "s", tmp_path / "t").tempo_max == 1800
    monkeypatch.setenv("HUGGSOS_CLAUDE_TEMPO_MAX", "90")
    assert lancador.montar_servico(tmp_path / "d.db", tmp_path / "s", tmp_path / "t").tempo_max == 90
    for ruim in ("0", "-5", "abc", "1.5"):
        monkeypatch.setenv("HUGGSOS_CLAUDE_TEMPO_MAX", ruim)
        with pytest.raises(RuntimeError, match="HUGGSOS_CLAUDE_TEMPO_MAX"):
            lancador.montar_servico(tmp_path / "d.db", tmp_path / "s", tmp_path / "t")


def test_valor_nao_hashavel_ou_base_perigosa_da_pedido_invalido(tmp_path, repo):
    s = _servico(tmp_path, repo)
    for pedido in ({"pedido": []}, {"pedido": {}}, {"pedido": "abrir", "projeto": "huggsos", "base": ""},
                   {"pedido": "abrir", "projeto": "huggsos", "base": "--orphan"}):
        assert list(lancador.atender(s, pedido)) == [{"erro": "pedido_invalido"}]
    assert not (tmp_path / "sessoes" / "worktrees").exists()


def test_falha_inesperada_vira_interno_sem_detalhe(tmp_path, repo, caplog):
    s = _servico(tmp_path, repo)
    assert list(lancador.atender(s, {"pedido": "abrir", "projeto": "huggsos", "base": "nao-existe"})) == \
        [{"erro": "interno"}]
    sessao = _abrir(s)

    def parar(nome):
        raise subprocess.TimeoutExpired(["podman", "stop", TOKEN], 30)
    s.executor.parar = parar
    assert list(lancador.atender(s, {"pedido": "interromper", "sessao": sessao})) == [{"erro": "interno"}]
    assert TOKEN not in caplog.text


def test_ler_pedido_limitado(monkeypatch):
    monkeypatch.setattr(lancador, "MAX_PEDIDO", 16)
    assert lancador.ler_pedido(io.BytesIO(b'{"pedido":"x"}\n')) == {"pedido": "x"}
    assert lancador.ler_pedido(io.BytesIO(b'{"pedido":"' + b"x" * 40 + b'"}\n')) is None
    assert lancador.ler_pedido(io.BytesIO(b"nao json\n")) is None
    assert lancador.ler_pedido(io.BytesIO(b"")) is None


def test_resposta_sem_linha_terminal_levanta():
    assert list(cliente.respostas([b'{"sessao":"a"}\n', b'{"fim":true}\n', b'{"x":1}\n'])) == \
        [{"sessao": "a"}, {"fim": True}]
    with pytest.raises(cliente.RespostaIncompleta):
        list(cliente.respostas([b'{"tipo":"texto"}\n']))


@pytest.mark.skipif(not hasattr(socket, "AF_UNIX"), reason="sem socket Unix nesta plataforma")
def test_socket_ida_e_volta(tmp_path, repo):
    import os
    import stat
    s = _servico(tmp_path, repo, _linhas("conversa_simples"))
    caminho = tmp_path / "lancador.sock"
    threading.Thread(target=lancador.servir, args=(caminho, s), daemon=True).start()
    for _ in range(100):
        if caminho.exists():
            break
        time.sleep(0.05)
    assert stat.S_IMODE(os.stat(caminho).st_mode) == 0o660
    resposta = list(cliente.pedir(caminho, {"pedido": "abrir", "projeto": "huggsos", "base": "main"}))
    assert resposta[-1] == {"fim": True}
    sessao = resposta[0]["sessao"]
    eventos = list(cliente.pedir(caminho, {"pedido": "mensagem", "sessao": sessao, "texto": "oi"}))
    assert eventos[-1] == {"fim": True} and len(eventos) > 1
    assert list(cliente.pedir(caminho, {"pedido": "nada"})) == [{"erro": "pedido_invalido"}]


def test_servir_poe_o_socket_em_0660_logo_apos_o_bind(tmp_path, monkeypatch):
    # roda também sem AF_UNIX: socket e chmod falsos
    ordem = []

    class Parar(Exception):
        pass

    class SocketFalso:
        def bind(self, caminho):
            ordem.append(("bind", caminho))

        def listen(self, n):
            ordem.append(("listen", n))

        def accept(self):
            raise Parar

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(lancador.socket, "AF_UNIX", 1, raising=False)
    monkeypatch.setattr(lancador.socket, "socket", lambda *a: SocketFalso())
    monkeypatch.setattr(lancador.os, "chmod", lambda caminho, modo: ordem.append(("chmod", modo)))
    with pytest.raises(Parar):
        lancador.servir(tmp_path / "l.sock", None)
    assert [o[0] for o in ordem] == ["bind", "chmod", "listen"] and ordem[1] == ("chmod", 0o660)
