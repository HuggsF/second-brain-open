"""Executor real: roda o argv sem shell, devolve as linhas, derruba o processo quando a leitura para."""
import subprocess
import sys
import time

import pytest

from core.sessoes_claude.executor_podman import ExecutorPodman, ProcessoFalhou


def _py(codigo):
    return [sys.executable, "-c", codigo]


def test_devolve_as_linhas_em_ordem():
    saida = list(ExecutorPodman().rodar(_py("print('a'); print('b'); print('c')"), None))
    assert saida == ["a", "b", "c"]


def test_fechar_cedo_mata_o_processo(tmp_path):
    batida = tmp_path / "batida"
    codigo = (f"import time; print('pronto', flush=True)\n"
              f"while True:\n"
              f"    open({str(batida)!r}, 'a').write('.'); time.sleep(0.02)")
    fluxo = ExecutorPodman().rodar(_py(codigo), None)
    assert next(fluxo) == "pronto"
    fluxo.close()
    time.sleep(0.2)
    antes = batida.stat().st_size if batida.exists() else 0
    time.sleep(0.3)
    depois = batida.stat().st_size if batida.exists() else 0
    assert antes == depois  # o processo não escreve mais: morreu


def test_saida_nao_zero_levanta_com_o_fim_do_stderr():
    codigo = "import sys; print('linha'); sys.stderr.write('x' * 2000 + 'FIM-DO-ERRO'); sys.exit(3)"
    fluxo = ExecutorPodman().rodar(_py(codigo), None)
    assert next(fluxo) == "linha"
    with pytest.raises(ProcessoFalhou) as erro:
        next(fluxo)
    mensagem = str(erro.value)
    assert "3" in mensagem and mensagem.endswith("FIM-DO-ERRO")
    assert len(mensagem) < 600


def test_parar_tolera_comando_que_falha():
    falha = lambda argv, **kw: subprocess.run(_py("import sys; sys.exit(125)"), **kw)  # contêiner que não existe
    ExecutorPodman(executar=falha).parar("sessao-x")


def test_parar_monta_o_comando_sem_shell():
    chamadas = []
    ex = ExecutorPodman(executar=lambda argv, **kw: chamadas.append((argv, kw)))
    ex.parar("sessao-x")
    assert chamadas[0][0] == ["podman", "stop", "-t", "5", "sessao-x"]
    assert "timeout" in chamadas[0][1] and not chamadas[0][1].get("shell")
