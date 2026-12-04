"""Serviço de sessões do Claude Code, com um Executor falso que devolve a saída real gravada nas fixtures."""
import json
import sqlite3
import subprocess
from pathlib import Path

import pytest

from core.nucleo import banco
from core.sessoes_claude.servico import SemToken, SessaoInexistente, SessaoOcupada, ServicoSessoes

FIXTURES = Path(__file__).parent / "fixtures" / "claude_stream"
TOKEN = "sk-ant-oat01-valor-falso-de-teste"


def _linhas(nome):
    return [l for l in (FIXTURES / f"{nome}.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]


class ExecutorFalso:
    def __init__(self, *saidas, cair_depois=None):
        self.saidas = list(saidas)
        self.cair_depois = cair_depois
        self.chamadas = []
        self.parados = []

    def rodar(self, argv, env):
        self.chamadas.append((argv, env))
        linhas = self.saidas.pop(0) if self.saidas else []
        for i, linha in enumerate(linhas):
            if self.cair_depois is not None and i == self.cair_depois:
                raise RuntimeError(f"contêiner derrubado (env tinha {env.get('CLAUDE_CODE_OAUTH_TOKEN')})")
            yield linha

    def parar(self, nome):
        self.parados.append(nome)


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


def _servico(tmp_path, repo, executor, token=lambda: TOKEN + "\n"):
    return ServicoSessoes(tmp_path / "demands.db", repo, tmp_path / "sessoes", executor, token)


def _linha(db, sessao):
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    try:
        return dict(c.execute("SELECT * FROM sessoes_claude WHERE id = ?", (sessao,)).fetchone())
    finally:
        c.close()


def _contar(db, sessao):
    c = sqlite3.connect(db)
    try:
        return c.execute("SELECT COUNT(*) FROM eventos_sessao WHERE sessao = ?", (sessao,)).fetchone()[0]
    finally:
        c.close()


def _marcar_ativa(db, sessao):
    c = banco.conectar(db)
    with c:
        c.execute("UPDATE sessoes_claude SET estado = 'ativa' WHERE id = ?", (sessao,))
    c.close()


def test_abrir_cria_worktree_e_linha_parada(tmp_path, repo):
    svc = _servico(tmp_path, repo, ExecutorFalso())
    sid = svc.abrir("huggsos", "main")
    linha = _linha(tmp_path / "demands.db", sid)
    assert linha["estado"] == "parada" and linha["mensagens"] == 0 and linha["projeto"] == "huggsos"
    assert linha["branch"] == f"sessao/{sid}"
    wt = Path(linha["worktree"])
    assert (wt / "LEIAME.md").exists()
    assert _git(wt, "rev-parse", "--abbrev-ref", "HEAD").strip() == f"sessao/{sid}"
    assert (tmp_path / "sessoes" / "estado" / sid).is_dir()


def test_enviar_grava_eventos_e_volta_para_parada(tmp_path, repo):
    ex = ExecutorFalso(_linhas("conversa_simples"))
    svc = _servico(tmp_path, repo, ex)
    sid = svc.abrir("huggsos", "main")
    eventos = list(svc.enviar(sid, "responda só OK"))
    assert [e.tipo for e in eventos] == ["inicio", "texto", "cota", "fim"]
    db = tmp_path / "demands.db"
    assert _contar(db, sid) == len(_linhas("conversa_simples"))
    linha = _linha(db, sid)
    assert linha["mensagens"] == 1 and linha["estado"] == "parada" and linha["processo"] is None
    argv = ex.chamadas[0][0]
    assert argv[argv.index("--session-id") + 1] == sid and argv[-1] == "responda só OK"
    assert [e["tipo"] for e in svc.eventos(sid)] == ["inicio", "texto", "cota", "fim"]
    assert [e["tipo"] for e in svc.eventos(sid, desde=svc.eventos(sid)[1]["id"])] == ["cota", "fim"]
    assert svc.eventos(sid)[1]["dados"]["texto"] == "OK"


def test_segunda_mensagem_usa_resume(tmp_path, repo):
    ex = ExecutorFalso(_linhas("conversa_simples"), _linhas("retomada"))
    svc = _servico(tmp_path, repo, ex)
    sid = svc.abrir("huggsos", "main")
    list(svc.enviar(sid, "um"))
    list(svc.enviar(sid, "dois"))
    argv = ex.chamadas[1][0]
    assert argv[argv.index("--resume") + 1] == sid and "--session-id" not in argv
    assert _linha(tmp_path / "demands.db", sid)["mensagens"] == 2


def test_outra_sessao_ativa_da_ocupada(tmp_path, repo):
    ex = ExecutorFalso(_linhas("conversa_simples"))
    svc = _servico(tmp_path, repo, ex)
    ativa, outra = svc.abrir("huggsos", "main"), svc.abrir("huggsos", "main")
    _marcar_ativa(tmp_path / "demands.db", ativa)
    with pytest.raises(SessaoOcupada):
        list(svc.enviar(outra, "oi"))
    with pytest.raises(SessaoOcupada):  # a mesma sessão, com uma mensagem ainda correndo
        list(svc.enviar(ativa, "oi"))
    assert ex.chamadas == []
    assert _linha(tmp_path / "demands.db", outra)["estado"] == "parada"


def test_sessao_inexistente(tmp_path, repo):
    svc = _servico(tmp_path, repo, ExecutorFalso())
    with pytest.raises(SessaoInexistente):
        list(svc.enviar("nao-existe", "oi"))
    with pytest.raises(SessaoInexistente):
        svc.interromper("nao-existe")


def test_sem_token_nao_abre_processo(tmp_path, repo):
    ex = ExecutorFalso(_linhas("conversa_simples"))
    svc = _servico(tmp_path, repo, ex, token=lambda: "  \n")
    sid = svc.abrir("huggsos", "main")
    with pytest.raises(SemToken):
        list(svc.enviar(sid, "oi"))
    assert ex.chamadas == [] and _linha(tmp_path / "demands.db", sid)["estado"] == "parada"


def test_processo_que_cai_grava_erro_e_fica_parada(tmp_path, repo):
    ex = ExecutorFalso(_linhas("conversa_simples"), _linhas("retomada"), cair_depois=2)
    svc = _servico(tmp_path, repo, ex)
    sid = svc.abrir("huggsos", "main")
    eventos = list(svc.enviar(sid, "oi"))
    assert eventos[-1].tipo == "erro" and eventos[-1].final
    db = tmp_path / "demands.db"
    gravados = svc.eventos(sid)
    assert [e["tipo"] for e in gravados] == ["inicio", "texto", "erro"]
    assert TOKEN not in json.dumps(gravados) and TOKEN not in json.dumps(eventos[-1].dados)
    linha = _linha(db, sid)
    assert linha["estado"] == "parada" and linha["processo"] is None
    ex.cair_depois = None
    list(svc.enviar(sid, "de novo"))  # a próxima retoma pelo id
    argv = ex.chamadas[1][0]
    assert argv[argv.index("--resume") + 1] == sid


def test_processo_que_termina_sem_resultado_grava_erro(tmp_path, repo):
    ex = ExecutorFalso(_linhas("conversa_simples")[:2])
    svc = _servico(tmp_path, repo, ex)
    sid = svc.abrir("huggsos", "main")
    assert list(svc.enviar(sid, "oi"))[-1].tipo == "erro"
    assert _linha(tmp_path / "demands.db", sid)["estado"] == "parada"


def test_linha_que_quebra_a_traducao_vira_desconhecido(tmp_path, repo):
    ruim = json.dumps({"type": "system", "subtype": "init", "tools": 5})  # tools não iterável: traduzir levanta
    ex = ExecutorFalso([ruim, "não é json", *_linhas("conversa_simples")])
    svc = _servico(tmp_path, repo, ex)
    sid = svc.abrir("huggsos", "main")
    tipos = [e.tipo for e in svc.enviar(sid, "oi")]
    assert tipos[:2] == ["desconhecido", "desconhecido"] and tipos[-1] == "fim"
    assert _linha(tmp_path / "demands.db", sid)["estado"] == "parada"


def test_env_sem_chave_de_api(tmp_path, repo, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-api03-nao-pode-entrar")
    ex = ExecutorFalso(_linhas("conversa_simples"))
    svc = _servico(tmp_path, repo, ex)
    sid = svc.abrir("huggsos", "main")
    list(svc.enviar(sid, "oi"))
    argv, env = ex.chamadas[0]
    assert "ANTHROPIC_API_KEY" not in env
    assert env["CLAUDE_CODE_OAUTH_TOKEN"] == TOKEN  # sem a quebra de linha
    assert TOKEN not in " ".join(argv)
    assert TOKEN not in json.dumps(svc.eventos(sid))


def test_limite_uso_marca_motivo(tmp_path, repo):
    limite = json.dumps({"type": "result", "subtype": "success", "is_error": True, "session_id": "x",
                         "result": "You've hit your session limit · resets 3:45pm"})
    ex = ExecutorFalso([_linhas("conversa_simples")[0], limite])
    svc = _servico(tmp_path, repo, ex)
    sid = svc.abrir("huggsos", "main")
    assert list(svc.enviar(sid, "oi"))[-1].tipo == "limite_uso"
    linha = _linha(tmp_path / "demands.db", sid)
    assert linha["motivo"] == "sem cota até 3:45pm" and linha["estado"] == "parada"


def test_interromper_chama_parar_e_fica_parada(tmp_path, repo):
    ex = ExecutorFalso()
    svc = _servico(tmp_path, repo, ex)
    sid = svc.abrir("huggsos", "main")
    _marcar_ativa(tmp_path / "demands.db", sid)
    svc.interromper(sid)
    assert ex.parados == [f"huggsos-claude-{sid}"]
    assert _linha(tmp_path / "demands.db", sid)["estado"] == "parada"


def test_parar_de_ler_derruba_o_processo(tmp_path, repo):
    ex = ExecutorFalso(_linhas("conversa_simples"))
    svc = _servico(tmp_path, repo, ex)
    sid = svc.abrir("huggsos", "main")
    fluxo = svc.enviar(sid, "oi")
    assert next(fluxo).tipo == "inicio"
    fluxo.close()
    assert ex.parados == [f"huggsos-claude-{sid}"]
    assert _linha(tmp_path / "demands.db", sid)["estado"] == "parada"


def test_consumidor_que_desconecta_grava_erro(tmp_path, repo):
    ex = ExecutorFalso(_linhas("conversa_simples"))
    svc = _servico(tmp_path, repo, ex)
    sid = svc.abrir("huggsos", "main")
    fluxo = svc.enviar(sid, "oi")
    next(fluxo)
    fluxo.close()
    gravados = svc.eventos(sid)
    assert [e["tipo"] for e in gravados] == ["inicio", "erro"]
    assert gravados[-1]["dados"]["erro"] == "consumidor desconectou"


def test_partida_recupera_sessao_ativa(tmp_path, repo):
    svc = _servico(tmp_path, repo, ExecutorFalso())
    ativa, parada = svc.abrir("huggsos", "main"), svc.abrir("huggsos", "main")
    _marcar_ativa(tmp_path / "demands.db", ativa)
    ex = ExecutorFalso()
    _servico(tmp_path, repo, ex)  # o lançador reiniciou
    linha = _linha(tmp_path / "demands.db", ativa)
    assert linha["estado"] == "parada" and linha["motivo"] == "lançador reiniciado"
    assert [(e["tipo"], e["dados"]["erro"]) for e in svc.eventos(ativa)] == [("erro", "lançador reiniciado")]
    assert ex.parados == [f"huggsos-claude-{ativa}"]
    assert svc.eventos(parada) == []


def test_tempo_max_vai_ao_comando(tmp_path, repo):
    ex = ExecutorFalso(_linhas("conversa_simples"))
    svc = ServicoSessoes(tmp_path / "demands.db", repo, tmp_path / "sessoes", ex, lambda: TOKEN, tempo_max=60)
    sid = svc.abrir("huggsos", "main")
    list(svc.enviar(sid, "oi"))
    argv = ex.chamadas[0][0]
    assert argv[argv.index("--timeout") + 1] == "60"


def test_fim_normal_nao_chama_parar(tmp_path, repo):
    ex = ExecutorFalso(_linhas("conversa_simples"))
    svc = _servico(tmp_path, repo, ex)
    sid = svc.abrir("huggsos", "main")
    list(svc.enviar(sid, "oi"))
    assert ex.parados == []


def test_token_some_do_evento_devolvido_e_do_gravado(tmp_path, repo):
    texto = json.dumps({"type": "assistant", "session_id": "x",
                        "message": {"content": [{"type": "text", "text": f"o token é {TOKEN.replace('sk-ant-', '')}"}]}})
    ex = ExecutorFalso([_linhas("conversa_simples")[0], texto, _linhas("conversa_simples")[-1]])
    segredo = TOKEN.replace("sk-ant-", "")  # sem o prefixo, o mascarador do trace não pega: só o replace do serviço
    svc = _servico(tmp_path, repo, ex, token=lambda: segredo)
    sid = svc.abrir("huggsos", "main")
    devolvidos = list(svc.enviar(sid, "oi"))
    assert devolvidos[1].tipo == "texto"
    assert segredo not in json.dumps([e.dados for e in devolvidos])
    assert segredo not in json.dumps(svc.eventos(sid))


def test_falha_ao_montar_o_comando_volta_para_parada(tmp_path, repo, monkeypatch):
    from core.sessoes_claude import servico as mod
    ex = ExecutorFalso(_linhas("conversa_simples"))
    svc = _servico(tmp_path, repo, ex)
    sid = svc.abrir("huggsos", "main")

    def quebra(*a, **k):
        raise ValueError("argv")
    monkeypatch.setattr(mod, "comando", quebra)
    list(svc.enviar(sid, "oi"))
    assert ex.chamadas == [] and _linha(tmp_path / "demands.db", sid)["estado"] == "parada"


def test_falha_ao_parar_conteiner_na_partida_nao_derruba(tmp_path, repo):
    svc = _servico(tmp_path, repo, ExecutorFalso())
    a, b = svc.abrir("huggsos", "main"), svc.abrir("huggsos", "main")
    _marcar_ativa(tmp_path / "demands.db", a)
    _marcar_ativa(tmp_path / "demands.db", b)

    class Quebrado(ExecutorFalso):
        def parar(self, nome):
            self.parados.append(nome)
            if len(self.parados) == 1:
                raise FileNotFoundError("podman")

    ex = Quebrado()
    _servico(tmp_path, repo, ex)
    assert [_linha(tmp_path / "demands.db", s)["estado"] for s in (a, b)] == ["parada", "parada"]
    assert sorted(ex.parados) == sorted(f"huggsos-claude-{s}" for s in (a, b))
