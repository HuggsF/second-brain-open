"""Executor de código: worktree próprio, teste novo falhando na base e passando na branch, suíte e portão de DEV.

Git só dentro de tmp_path; o produtor é falso (a implementação real só entra com a Fase 0).
"""
import json
import shlex
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

from core import evidencias, executor_codigo
from core.demand_lifecycle import DemandLifecycleService, Phase
from core.nucleo import banco

AGORA = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)
CRITERIO = {"metrica": "somas erradas por dia", "linha_base": "3", "alvo": "0"}
PY = sys.executable.replace("\\", "/")
SUITE = [PY, "-m", "pytest", "-q", "-p", "no:cacheprovider"]
TESTE = "tests/test_calc.py"
CORRECAO = "def soma(a, b):\n    return a + b\n"
TESTE_NOVO = "from app.calc import soma\n\n\ndef test_soma():\n    assert soma(2, 2) == 4\n"


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "repo"
    (r / "app").mkdir(parents=True)
    (r / "app" / "__init__.py").write_text("")
    (r / "app" / "calc.py").write_text("def soma(a, b):\n    return a - b\n")
    subprocess.run(["git", "init", "-q", "-b", "main", str(r)], check=True)
    for k, v in (("user.name", "Teste"), ("user.email", "teste@example.invalid"), ("commit.gpgsign", "false")):
        git(r, "config", k, v)
    git(r, "add", "-A")
    git(r, "commit", "-q", "-m", "base")
    return r


@pytest.fixture
def svc(tmp_path, monkeypatch):
    monkeypatch.setenv("HUGGSOS_WORKTREES", str(tmp_path / "wt"))
    monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")  # o pytest de dentro sobe mais rápido
    s = DemandLifecycleService(tmp_path / "demands.db")
    banco.preparar(s.db_path)
    return s


def _demanda(svc, trilha="correcao_direta", caminhos=("app", "tests")):
    id = svc.create_demand("Soma errada", "a soma subtrai").id
    svc.update_artefact(id, "criterio_sucesso", CRITERIO)
    svc.update_artefact(id, "triagem", {"produto": "portal", "t1": False, "t2": False, "t3": False, "t4": True,
                                        "trilha": trilha, "aprovada_por": "politica",
                                        "aprovada_em": AGORA.isoformat(), "criterios_de_aceite": ["soma certa"]})
    svc.transition(id, Phase.SPIKE, actor="teste")
    svc.transition(id, Phase.SPEC, actor="teste")
    svc.update_artefact(id, "plano", {"caminhos": list(caminhos), "passos": ["corrigir"], "criterio_sucesso": CRITERIO})
    if trilha == "correcao_direta":
        svc.update_artefact(id, "teste_reproducao", {"teste": TESTE, "comando": shlex.join([*SUITE, TESTE])})
    svc.transition(id, Phase.DEV, actor="teste")
    return id


class Produtor:
    def __init__(self, arquivos):
        self.arquivos, self.chamadas = arquivos, []

    def produzir(self, worktree: Path, demanda: dict) -> None:
        self.chamadas.append(demanda["id"])
        for rel, texto in self.arquivos.items():
            (worktree / rel).parent.mkdir(parents=True, exist_ok=True)
            (worktree / rel).write_text(texto)


def BOM():
    return Produtor({TESTE: TESTE_NOVO, "app/calc.py": CORRECAO})


def _executar(svc, id, repo, produtor):
    return executor_codigo.executar(svc, svc.db_path, id, AGORA, repo=repo, base="main", comando_testes=SUITE,
                                    produtor=produtor)


def _lote(svc):
    c = banco.conectar(svc.db_path)
    try:
        return c.execute("SELECT demanda, branch, estado FROM lote").fetchall()
    finally:
        c.close()


@pytest.mark.parametrize("valor, ligado", [("1", True), ("0", False), ("sim", False), ("", False), (None, False)])
def test_interruptor(monkeypatch, valor, ligado):
    if valor is None:
        monkeypatch.delenv("HUGGSOS_EXECUTOR_CODIGO", raising=False)
    else:
        monkeypatch.setenv("HUGGSOS_EXECUTOR_CODIGO", valor)
    assert executor_codigo.ligado() is ligado


def test_ambiente_sem_segredos():
    amb = executor_codigo.ambiente({"PATH": "/bin", "HOME": "/h", "OPENROUTER_API_KEY": "x", "GITHUB_TOKEN": "x",
                                    "DB_PASSWORD": "x", "MEU_SECRET": "x", "SSH_KEY_PATH": "/k",
                                    "URL": "https://u:p@host/x", "KEYBOARD": "br", "SSH_AUTH_SOCK": "/s"})
    assert amb == {"PATH": "/bin", "HOME": "/h", "SSH_KEY_PATH": "/k", "KEYBOARD": "br", "SSH_AUTH_SOCK": "/s"}


def test_falha_antes_passa_depois_avanca_e_entra_no_lote(svc, repo):
    id = _demanda(svc)
    parecer = _executar(svc, id, repo, BOM())
    assert parecer.passa, parecer.motivos
    d = svc.get_demand(id)
    assert d.phase == Phase.DONE and d.artefacts["evidence"]["suite_verde"] is True
    assert _lote(svc) == [(id, f"demanda/{id}", "pronto")]
    (ev,) = evidencias.da_demanda(svc.db_path, id)
    assert ev["fase"] == "dev" and ev["dono"] == "executor" and ev["passa"]
    assert "failed" in ev["dados"]["evidencia"]["antes"] and "passed" in ev["dados"]["evidencia"]["depois"]
    assert sorted(a for a, _, _ in ev["dados"]["arquivos"]) == ["app/calc.py", TESTE]
    # comitou na branch, com o autor do repo; a principal não mudou e nada foi removido
    assert git(repo, "log", "-1", "--format=%an", f"demanda/{id}").strip() == "Teste"
    assert git(repo, "rev-list", "--count", "main").strip() == "1"
    assert "a - b" in (repo / "app" / "calc.py").read_text()


def test_leve_para_em_review(svc, repo):
    id = _demanda(svc, trilha="leve")
    assert _executar(svc, id, repo, BOM()).passa
    assert svc.get_demand(id).phase == Phase.REVIEW and _lote(svc) == []


def test_teste_que_ja_passava_nao_reproduz(svc, repo):
    id = _demanda(svc)
    ja_passa = "from app.calc import soma\n\n\ndef test_soma():\n    assert soma(0, 0) == 0\n"
    parecer = _executar(svc, id, repo, Produtor({TESTE: ja_passa, "app/calc.py": CORRECAO}))
    assert not parecer.passa and any("não reproduz" in m for m in parecer.motivos)
    assert svc.get_demand(id).phase == Phase.DEV and _lote(svc) == []
    assert git(repo, "rev-list", "--count", f"demanda/{id}").strip() == "1"  # reprovado não comita


def test_diff_fora_dos_caminhos_reprova(svc, repo):
    id = _demanda(svc, caminhos=("tests",))
    parecer = _executar(svc, id, repo, BOM())
    assert not parecer.passa and any("fora dos caminhos" in m and "app/calc.py" in m for m in parecer.motivos)


def test_segredo_no_diff_reprova(svc, repo):
    id = _demanda(svc)
    parecer = _executar(svc, id, repo, Produtor({TESTE: TESTE_NOVO,
                                                 "app/calc.py": CORRECAO + 'senha = "naoehsegredo"\n'}))
    assert not parecer.passa and any("segredo" in m for m in parecer.motivos)
    assert "naoehsegredo" not in json.dumps(evidencias.da_demanda(svc.db_path, id))


def test_terceira_devolucao_bloqueia(svc, repo):
    id = _demanda(svc)
    vazio = Produtor({})
    for _ in range(2):
        assert not _executar(svc, id, repo, vazio).passa
        assert svc.get_demand(id).phase == Phase.DEV
    assert not _executar(svc, id, repo, vazio).passa
    d = svc.get_demand(id)
    assert d.phase == Phase.BLOCKED and d.blocked_metadata["blocked_by"] == "executor"


class RelayParado:
    def enviar(self, *a, **k):
        raise AssertionError("DEV não vai ao relay")

    def consultar(self, *a, **k):
        raise AssertionError("DEV não vai ao relay")


def _volta(svc, produtor):
    from core import orquestrador
    return orquestrador.volta(svc, svc.db_path, RelayParado(), AGORA, donos=(), disponivel_usd=0.0,
                              estimativa_usd=0.0, produtor=produtor)


def test_orquestrador_chama_o_executor_quando_ligado(svc, repo, monkeypatch):
    id = _demanda(svc)
    monkeypatch.setenv("HUGGSOS_EXECUTOR_CODIGO", "1")
    monkeypatch.setenv("HUGGSOS_REPO", str(repo))
    monkeypatch.setenv("HUGGSOS_BASE", "main")
    monkeypatch.setenv("HUGGSOS_TESTES", json.dumps(SUITE))
    produtor = BOM()
    assert _volta(svc, produtor) == {id: "done"}
    assert produtor.chamadas == [id] and _lote(svc) == [(id, f"demanda/{id}", "pronto")]


def test_orquestrador_desligado_ou_sem_configuracao_espera(svc, repo, monkeypatch):
    id = _demanda(svc)
    produtor = BOM()
    monkeypatch.delenv("HUGGSOS_EXECUTOR_CODIGO", raising=False)
    assert _volta(svc, produtor) == {}
    monkeypatch.setenv("HUGGSOS_EXECUTOR_CODIGO", "1")
    monkeypatch.setenv("HUGGSOS_REPO", str(repo))
    monkeypatch.setenv("HUGGSOS_TESTES", "não é json")
    assert _volta(svc, produtor) == {id: "executor sem configuração"}
    monkeypatch.setenv("HUGGSOS_TESTES", json.dumps(SUITE))
    assert _volta(svc, None) == {id: "executor sem produtor (Fase 0)"}
    assert produtor.chamadas == [] and svc.get_demand(id).phase == Phase.DEV


def test_nova_tentativa_com_a_base_avancada_compara_com_o_merge_base(svc, repo):
    id = _demanda(svc)
    assert not _executar(svc, id, repo, Produtor({})).passa  # cria o worktree na base de agora
    (repo / "outro.txt").write_text("a base andou\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "a base andou")
    parecer = _executar(svc, id, repo, BOM())
    assert parecer.passa, parecer.motivos
    ev = evidencias.da_demanda(svc.db_path, id)[-1]
    assert sorted(a for a, _, _ in ev["dados"]["arquivos"]) == ["app/calc.py", TESTE]


def test_outra_execucao_com_a_trava_sai_sem_fazer_nada(svc, repo, monkeypatch):
    from core.sync_lock import sync_lock
    id = _demanda(svc)
    produtor = BOM()
    with sync_lock(executor_codigo.trava(svc.db_path, id)):
        parecer = _executar(svc, id, repo, produtor)
        assert parecer.motivos == [executor_codigo.OCUPADO]
        monkeypatch.setenv("HUGGSOS_EXECUTOR_CODIGO", "1")
        monkeypatch.setenv("HUGGSOS_REPO", str(repo))
        monkeypatch.setenv("HUGGSOS_TESTES", json.dumps(SUITE))
        assert _volta(svc, produtor) == {id: "executor ocupado"}
    assert produtor.chamadas == [] and evidencias.da_demanda(svc.db_path, id) == []
    assert svc.get_demand(id).phase == Phase.DEV
