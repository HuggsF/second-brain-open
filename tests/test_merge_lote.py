"""Merge do lote: só o item pronto e aprovado, sem --force nem reescrita; remoto bare em tmp_path, nada de rede."""
import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone

import pytest

from core import evidencias, merge_lote
from core.confirmacoes import Confirmacoes
from core.nucleo import banco, outbox
from core.portoes import Parecer

AGORA = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)
PY = sys.executable.replace("\\", "/")
SUITE = [PY, "-c", "pass"]


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout


def _commit(repo, rel, texto, msg):
    (repo / rel).write_text(texto)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", msg)


@pytest.fixture
def repo(tmp_path):
    remoto, r = tmp_path / "remoto.git", tmp_path / "repo"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(remoto)], check=True)
    r.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main", str(r)], check=True)
    for k, v in (("user.name", "Teste"), ("user.email", "teste@example.invalid"), ("commit.gpgsign", "false")):
        git(r, "config", k, v)
    _commit(r, "a.txt", "um\n", "base")
    git(r, "remote", "add", "origin", str(remoto))
    git(r, "push", "-q", "origin", "main")  # remoto bare local: nenhum push sai da máquina
    return r


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("HUGGSOS_MERGE_LOTE", "1")
    monkeypatch.delenv("HUGGSOS_DEPLOY", raising=False)
    d = tmp_path / "demands.db"
    banco.preparar(d)
    return d


def _item(db, repo, id, arquivo="b.txt", verde=True):
    git(repo, "checkout", "-q", "-b", f"demanda/{id}", "main")
    _commit(repo, arquivo, f"de {id}\n", f"fix({id})")
    git(repo, "checkout", "-q", "main")
    c = banco.conectar(db)
    with c:
        c.execute("INSERT INTO lote (demanda, branch, estado, quando) VALUES (?, ?, 'pronto', ?)",
                  (id, f"demanda/{id}", AGORA.isoformat()))
    c.close()
    evidencias.gravar(db, id, "dev", "executor", Parecer(verde, [] if verde else ["x"]),
                      {"evidencia": {"antes": "1 failed", "depois": "1 passed", "metrica": "m: 1 → 0"},
                       "arquivos": [[arquivo, 1, 0]]}, AGORA)


def _responder(db, id, resposta="aprovada"):
    cf = Confirmacoes(db)
    cf.responder(cf.armar(id, AGORA), resposta, "", AGORA)


def _estado(db, id):
    c = banco.conectar(db)
    try:
        return c.execute("SELECT estado, resultado FROM lote WHERE demanda = ?", (id,)).fetchone()
    finally:
        c.close()


def _aplicar(db, repo, deploy=None):
    return merge_lote.aplicar_aprovadas(db, AGORA, repo=repo, principal="main", deploy=deploy, comando_testes=SUITE)


@pytest.mark.parametrize("valor, ligado", [("1", True), ("true", False), ("", False), (None, False)])
def test_interruptor(monkeypatch, valor, ligado):
    if valor is None:
        monkeypatch.delenv("HUGGSOS_MERGE_LOTE", raising=False)
    else:
        monkeypatch.setenv("HUGGSOS_MERGE_LOTE", valor)
    assert merge_lote.ligado() is ligado


def test_item_pronto_gera_uma_confirmacao_so(db, repo):
    _item(db, repo, "DEM-001")
    pedidos = merge_lote.pedir(db, AGORA)
    assert list(pedidos) == ["DEM-001"]  # com um item só não há "aprovar tudo"
    assert merge_lote.pedir(db, AGORA + timedelta(hours=1)) == pedidos  # a mesma volta de novo não pede outra
    c = banco.conectar(db)
    n_ped = c.execute("SELECT COUNT(*) FROM aprovacoes WHERE efeito IN ('lote', 'lote_tudo')").fetchone()[0]
    avisos = c.execute("SELECT dados FROM outbox WHERE efeito = ?", (outbox.AVISO,)).fetchall()
    c.close()
    assert n_ped == 1 and len(avisos) == 1
    assert {json.loads(a)["aprovacao_id"] for (a,) in avisos} == set(pedidos.values())
    _responder(db, pedidos["DEM-001"], "recusada")
    assert "DEM-001" not in merge_lote.pedir(db, AGORA + timedelta(hours=2))  # respondido não pede de novo


def test_merge_limpo_e_deploy(db, repo, tmp_path):
    _item(db, repo, "DEM-001")
    _responder(db, merge_lote.pedir(db, AGORA)["DEM-001"])
    marca = tmp_path / "deploy.txt"
    deploy = [PY, "-c", f"open({str(marca)!r}, 'w').write('ok')"]
    assert _aplicar(db, repo, deploy) == {"DEM-001": "publicado"}
    assert marca.read_text() == "ok"
    remoto = tmp_path / "remoto.git"
    assert "Merge branch 'demanda/DEM-001'" in git(remoto, "log", "-1", "--format=%s", "main")
    assert git(repo, "rev-parse", "--verify", "demanda/DEM-001").strip()  # a branch continua
    assert _aplicar(db, repo, deploy) == {}  # já aplicado: não repete


def test_sem_deploy_fica_mergeado(db, repo):
    _item(db, repo, "DEM-001")
    _responder(db, merge_lote.pedir(db, AGORA)["DEM-001"])
    assert _aplicar(db, repo) == {"DEM-001": "mergeado"}


def test_conflito_aborta(db, repo, tmp_path):
    _item(db, repo, "DEM-001", arquivo="a.txt")
    _commit(repo, "a.txt", "outro\n", "muda a principal")
    git(repo, "push", "-q", "origin", "main")
    _responder(db, merge_lote.pedir(db, AGORA)["DEM-001"])
    antes = git(tmp_path / "remoto.git", "rev-parse", "main")
    assert _aplicar(db, repo) == {"DEM-001": "conflito"}
    assert not (repo / ".git" / "MERGE_HEAD").exists() and git(repo, "status", "--porcelain") == ""
    assert git(tmp_path / "remoto.git", "rev-parse", "main") == antes


def test_suite_vermelha_falha_sem_push(db, repo, tmp_path):
    _item(db, repo, "DEM-001")
    _responder(db, merge_lote.pedir(db, AGORA)["DEM-001"])
    antes = git(tmp_path / "remoto.git", "rev-parse", "main")
    r = merge_lote.aplicar_aprovadas(db, AGORA, repo=repo, principal="main", deploy=None,
                                     comando_testes=[PY, "-c", "raise SystemExit(1)"])
    assert r == {"DEM-001": "falhou"} and git(tmp_path / "remoto.git", "rev-parse", "main") == antes
    assert len(_estado(db, "DEM-001")[1]) <= merge_lote.MAX_RESULTADO


def test_sem_aprovacao_nao_aplica(db, repo):
    _item(db, repo, "DEM-001")
    merge_lote.pedir(db, AGORA)
    assert merge_lote.aplicar_aprovado(db, "DEM-001", AGORA, repo=repo, principal="main", deploy=None,
                                       comando_testes=SUITE) is None
    assert _estado(db, "DEM-001")[0] == "pronto"


def test_desligado_nao_faz_nada(db, repo, monkeypatch, tmp_path):
    _item(db, repo, "DEM-001")
    _responder(db, merge_lote.pedir(db, AGORA)["DEM-001"])
    monkeypatch.delenv("HUGGSOS_MERGE_LOTE")
    antes = git(tmp_path / "remoto.git", "rev-parse", "main")
    assert _aplicar(db, repo) == {}
    assert _estado(db, "DEM-001")[0] == "pronto" and git(tmp_path / "remoto.git", "rev-parse", "main") == antes


def test_aprovar_tudo_aplica_um_por_vez(db, repo):
    _item(db, repo, "DEM-001")
    _item(db, repo, "DEM-002", arquivo="c.txt")
    _responder(db, merge_lote.pedir(db, AGORA)["tudo"])
    assert _aplicar(db, repo) == {"DEM-001": "mergeado", "DEM-002": "mergeado"}


def test_aprovar_tudo_com_item_vermelho_nao_aplica_nenhum(db, repo, tmp_path):
    _item(db, repo, "DEM-001")
    _item(db, repo, "DEM-002", arquivo="c.txt", verde=False)
    assert "tudo" not in merge_lote.pedir(db, AGORA)  # o botão nem aparece
    c = banco.conectar(db)
    with c:  # mesmo um "aprovar tudo" pedido antes, com os dois verdes, não aplica agora
        aid = Confirmacoes.pedir_acao(c, "Merge e deploy de DEM-001, DEM-002", AGORA, efeito="lote_tudo")
    c.close()
    _responder(db, aid)
    antes = git(tmp_path / "remoto.git", "rev-parse", "main")
    assert _aplicar(db, repo) == {}
    assert _estado(db, "DEM-001")[0] == "pronto" and git(tmp_path / "remoto.git", "rev-parse", "main") == antes


def test_pendentes(db, repo):
    _item(db, repo, "DEM-001")
    pedido = merge_lote.pedir(db, AGORA)["DEM-001"]
    assert merge_lote.pendentes(db) is False
    _responder(db, pedido)
    assert merge_lote.pendentes(db) is True
    _aplicar(db, repo)
    assert merge_lote.pendentes(db) is False


def _cli(db, *args):
    from unittest import mock
    from click.testing import CliRunner
    from cli import cli
    from config import settings
    with mock.patch.object(settings, "demands_db", db):
        return CliRunner().invoke(cli, list(args))


def test_cli_lote_aplicar(db, repo, monkeypatch):
    import cli
    monkeypatch.setattr(cli, "_LOTE_AVISADO", set())
    _item(db, repo, "DEM-001")
    _responder(db, merge_lote.pedir(db, AGORA)["DEM-001"])
    monkeypatch.setenv("HUGGSOS_MERGE_LOTE", "0")
    r = _cli(db, "lote", "aplicar")
    assert r.exit_code == 0 and "desligado" in r.output and _estado(db, "DEM-001")[0] == "pronto"
    monkeypatch.setenv("HUGGSOS_MERGE_LOTE", "1")
    monkeypatch.delenv("HUGGSOS_DEPLOY", raising=False)
    monkeypatch.setenv("HUGGSOS_REPO", str(repo))
    monkeypatch.setenv("HUGGSOS_BASE", "main")
    monkeypatch.setenv("HUGGSOS_TESTES", json.dumps(SUITE))
    monkeypatch.setenv("HUGGSOS_DEPLOY", "não é json")
    r = _cli(db, "lote", "aplicar")
    assert "sem configuração" in r.output and _estado(db, "DEM-001")[0] == "pronto"
    monkeypatch.delenv("HUGGSOS_DEPLOY")
    r = _cli(db, "lote", "aplicar")
    assert r.exit_code == 0 and "DEM-001: mergeado" in r.output, r.output


def test_despachante_aplica_o_lote_aprovado(db, repo, monkeypatch):
    from unittest import mock
    _item(db, repo, "DEM-001")
    _responder(db, merge_lote.pedir(db, AGORA)["DEM-001"])
    for k, v in (("HUGGSOS_REPO", str(repo)), ("HUGGSOS_TESTES", json.dumps(SUITE)),
                 ("HUGGSOS_LINK_BASE", "https://painel.exemplo")):
        monkeypatch.setenv(k, v)
    with mock.patch("cli._servico_demandas", return_value=(None, {})), \
            mock.patch("core.despachante.processar", return_value=0):
        r = _cli(db, "despachante", "--uma-vez")
    assert r.exit_code == 0 and "lote DEM-001: mergeado" in r.output, r.output


def test_sem_precondicao_adia_sem_perder_a_aprovacao(db, repo):
    _item(db, repo, "DEM-001")
    _responder(db, merge_lote.pedir(db, AGORA)["DEM-001"])
    _commit(repo, "local.txt", "x\n", "commit local sem push")
    assert _aplicar(db, repo) == {"DEM-001": "adiado"}
    estado, resultado = _estado(db, "DEM-001")
    assert estado == "pronto" and "origin não tem" in resultado
    assert merge_lote.pendentes(db) is True
    assert merge_lote.pendentes(db, AGORA + timedelta(minutes=1)) is False  # o despachante espera antes de tentar
    assert merge_lote.pendentes(db, AGORA + timedelta(minutes=11)) is True
    git(repo, "push", "-q", "origin", "main")  # o mantenedor resolve; a mesma aprovação vale
    assert _aplicar(db, repo) == {"DEM-001": "mergeado"}


def test_outro_processo_com_a_trava_do_lote_sai_sem_fazer_nada(db, repo):
    from core.sync_lock import sync_lock
    _item(db, repo, "DEM-001")
    _responder(db, merge_lote.pedir(db, AGORA)["DEM-001"])
    avisos = []
    with sync_lock(merge_lote.trava(db)):
        r = merge_lote.aplicar_aprovadas(db, AGORA, repo=repo, principal="main", deploy=None, comando_testes=SUITE,
                                         relatar=avisos.append)
    assert r == {} and _estado(db, "DEM-001")[0] == "pronto" and any("outro processo" in a for a in avisos)


def test_deploy_que_falha_depois_do_push_tem_estado_proprio(db, repo, tmp_path):
    _item(db, repo, "DEM-001")
    _responder(db, merge_lote.pedir(db, AGORA)["DEM-001"])
    assert _aplicar(db, repo, [PY, "-c", "raise SystemExit(1)"]) == {"DEM-001": "deploy_falhou"}
    assert "Merge branch 'demanda/DEM-001'" in git(tmp_path / "remoto.git", "log", "-1", "--format=%s", "main")


def test_lote_sem_configuracao_avisa_uma_vez_por_processo(db, monkeypatch):
    import cli
    monkeypatch.setattr(cli, "_LOTE_AVISADO", set())
    monkeypatch.delenv("HUGGSOS_REPO", raising=False)
    avisos = []
    for _ in range(3):
        assert cli._aplicar_lote(avisos.append) == {}
    assert len(avisos) == 1 and "sem configuração" in avisos[0]
