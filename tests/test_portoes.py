"""Portões em código: cada regra que falha sozinha reprova e aparece no motivo; o modelo nunca julga."""
import pytest

from core import portoes

CRITERIO = {"metrica": "falhas por dia", "linha_base": "4", "alvo": "0"}
DEMANDA = {"criterio_sucesso": CRITERIO, "evidencia": "SELECT efeito FROM outbox: 4 linhas"}


def _achado(**troca):
    base = {"resumo": "o despachante cai", "causa": "timeout curto",
            "evidencia": "log 03/12; SELECT efeito FROM outbox: 4 linhas", "criterio_sucesso": dict(CRITERIO)}
    return {"achado": {**base, **troca}}


def _plano(**troca):
    base = {"caminhos": ["core/despachante.py", "tests/"], "passos": ["teste", "correção"],
            "criterio_sucesso": dict(CRITERIO)}
    return {"plano": {**base, **troca}}


TESTE = {"teste": "test_timeout", "comando": "pytest tests/test_despachante.py -q"}


def test_spike_bom_passa():
    p = portoes.portao_spike(_achado(), DEMANDA)
    assert p.passa and p.motivos == []


@pytest.mark.parametrize("artefato, trecho", [
    ({}, "achado"),
    ({"achado": "texto"}, "achado"),
    (_achado(resumo=" "), "resumo"),
    (_achado(causa=""), "causa"),
    (_achado(evidencia=""), "evidencia"),
    (_achado(evidencia="só o log"), "evidência da proposta"),
    (_achado(criterio_sucesso={**CRITERIO, "alvo": "1"}), "criterio_sucesso"),
    (_achado(criterio_sucesso=None), "criterio_sucesso"),
])
def test_spike_cada_regra_reprova(artefato, trecho):
    p = portoes.portao_spike(artefato, DEMANDA)
    assert not p.passa and any(trecho in m for m in p.motivos), p.motivos


def test_spike_sem_evidencia_na_demanda_nao_exige_citacao():
    assert portoes.portao_spike(_achado(evidencia="só o log"), {"criterio_sucesso": CRITERIO}).passa


def test_spec_bom_passa_e_correcao_direta_exige_teste():
    assert portoes.portao_spec(_plano(), DEMANDA, "leve").passa
    p = portoes.portao_spec(_plano(), DEMANDA, "correcao_direta")
    assert not p.passa and any("teste_reproducao" in m for m in p.motivos)
    assert portoes.portao_spec({**_plano(), "teste_reproducao": TESTE}, DEMANDA, "correcao_direta").passa


@pytest.mark.parametrize("artefato, trecho", [
    ({}, "plano"),
    (_plano(caminhos=[]), "caminhos"),
    (_plano(caminhos=["../fora.py"]), "caminhos"),
    (_plano(caminhos=["/etc/passwd"]), "caminhos"),
    (_plano(caminhos=["C:/x.py"]), "caminhos"),
    (_plano(caminhos=[""]), "caminhos"),
    (_plano(passos=[]), "passos"),
    (_plano(criterio_sucesso={**CRITERIO, "metrica": "outra"}), "criterio_sucesso"),
    ({**_plano(), "teste_reproducao": {"teste": "x"}}, "teste_reproducao"),
])
def test_spec_cada_regra_reprova(artefato, trecho):
    p = portoes.portao_spec(artefato, DEMANDA, "correcao_direta")
    assert not p.passa and any(trecho in m for m in p.motivos), p.motivos


EVIDENCIA = {"comandos": ["pytest tests/test_x.py"], "antes": "1 failed in 0.1s", "depois": "1 passed in 0.1s",
             "suite_verde": True, "metrica": "falhas por dia: 0"}
PLANO = _plano()["plano"]


def test_dev_bom_passa():
    p = portoes.portao_dev(EVIDENCIA, PLANO, ["core/despachante.py", "tests/test_x.py"], "+ espera = 30\n")
    assert p.passa, p.motivos


@pytest.mark.parametrize("evidencia, arquivos, diff, trecho", [
    ({**EVIDENCIA, "comandos": []}, [], "", "comandos"),
    ({**EVIDENCIA, "antes": "1 passed"}, [], "", "antes"),
    ({**EVIDENCIA, "antes": ""}, [], "", "antes"),
    ({**EVIDENCIA, "depois": "1 failed, 2 passed"}, [], "", "depois"),
    ({**EVIDENCIA, "suite_verde": "sim"}, [], "", "suite_verde"),
    ({**EVIDENCIA, "metrica": " "}, [], "", "metrica"),
    (EVIDENCIA, ["core/outro.py"], "", "core/outro.py"),
    (EVIDENCIA, ["core/despachante.py.bak"], "", "core/despachante.py.bak"),
    (EVIDENCIA, [], "+ chave = 'sk-" + "a" * 30 + "'", "segredo"),
    (EVIDENCIA, [], "+-----BEGIN OPENSSH PRIVATE KEY-----", "segredo"),
    (EVIDENCIA, [], '+TELEGRAM_TOKEN="123456789:' + "A" * 35 + '"', "segredo"),
    (EVIDENCIA, [], '+password = "hunter22"', "segredo"),
])
def test_dev_cada_regra_reprova(evidencia, arquivos, diff, trecho):
    p = portoes.portao_dev(evidencia, PLANO, arquivos, diff)
    assert not p.passa and any(trecho in m for m in p.motivos), p.motivos


def test_dev_motivo_nao_repete_o_segredo():
    segredo = "ghp_" + "b" * 40
    p = portoes.portao_dev(EVIDENCIA, PLANO, [], f"+ t = '{segredo}'")
    assert not p.passa and segredo not in " ".join(p.motivos)


def test_pass_sem_evidencia_vira_reprovacao():
    ok = portoes.Parecer(True, [])
    assert portoes.com_evidencia(ok, {"comandos": ["x"]}) == ok
    for vazia in (None, {}, "", []):
        p = portoes.com_evidencia(ok, vazia)
        assert not p.passa and p.motivos == ["PASS sem evidência"]
    ruim = portoes.Parecer(False, ["x"])
    assert portoes.com_evidencia(ruim, None) == ruim
