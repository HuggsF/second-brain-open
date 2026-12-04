"""Orquestrador: leva a demanda de fase em fase pelo dono, e o portão em código decide. Relay falso, sem socket."""
import json
from datetime import datetime, timedelta, timezone

import pytest

from core import evidencias, orquestrador, pausa
from core.demand_lifecycle import DemandLifecycleService, Phase
from core.nucleo import banco
from core.ponte import PonteFalhou

AGORA = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)
CRITERIO = {"metrica": "falhas por dia", "linha_base": "4", "alvo": "0"}
EVIDENCIA = "SELECT efeito FROM outbox: 4 linhas"
ACHADO = {"achado": {"resumo": "cai", "causa": "timeout", "evidencia": f"log; {EVIDENCIA}",
                     "criterio_sucesso": CRITERIO}}
PLANO = {"plano": {"caminhos": ["core/x.py"], "passos": ["teste"], "criterio_sucesso": CRITERIO}}
DONOS = ("esteira",)


class RelayFalso:
    def __init__(self):
        self.enviados, self.respostas, self.status, self.falhar = [], {}, {}, False

    def enviar(self, texto, id, agente=None):
        if self.falhar:
            raise PonteFalhou("fora")
        self.enviados.append((texto, id, agente))
        return f"d{len(self.enviados)}"

    def consultar(self, entrega, agente=None):
        return {"status": self.status.get(entrega, "running"), "resposta": self.respostas.get(entrega),
                "espera_pessoa": False}

    def responder(self, resposta, status="completed"):
        entrega = f"d{len(self.enviados)}"
        self.status[entrega] = status
        self.respostas[entrega] = resposta if isinstance(resposta, str) else f"Pronto:\n```json\n{json.dumps(resposta)}\n```"


def _triagem(trilha="leve", aprovada_por="politica"):
    return {"produto": "portal", "t1": False, "t2": False, "t3": False, "t4": True, "trilha": trilha,
            "aprovada_por": aprovada_por, "aprovada_em": AGORA.isoformat() if aprovada_por else "",
            "criterios_de_aceite": ["a tela abre"]}


@pytest.fixture
def svc(tmp_path):
    s = DemandLifecycleService(tmp_path / "demands.db")
    banco.preparar(s.db_path)
    return s


def _demanda(svc, fase=Phase.SPIKE, trilha="leve"):
    id = svc.create_demand("Despachante cai", "o despachante cai às vezes").id
    svc.update_artefact(id, "criterio_sucesso", CRITERIO)
    svc.update_artefact(id, "evidencia", EVIDENCIA)
    svc.update_artefact(id, "triagem", _triagem(trilha))
    svc.transition(id, Phase.SPIKE, actor="politica")
    if fase == Phase.SPEC:
        svc.update_artefact(id, "achado", ACHADO["achado"])
        svc.transition(id, Phase.SPEC, actor="orquestrador")
    return id


def _volta(svc, relay, agora=AGORA, donos=DONOS, disponivel=1.0, estimativa=0.5):
    return orquestrador.volta(svc, svc.db_path, relay, agora, donos=donos, disponivel_usd=disponivel,
                              estimativa_usd=estimativa)


def _reserva(svc, chave):
    c = banco.conectar(svc.db_path)
    try:
        return c.execute("SELECT status, estimado, real FROM reservas WHERE chave = ?", (chave,)).fetchone()
    finally:
        c.close()


def test_politica_aprova_e_envia_na_spike(svc):
    id = svc.create_demand("t", "d").id
    svc.update_artefact(id, "criterio_sucesso", CRITERIO)
    svc.update_artefact(id, "triagem", _triagem(aprovada_por=""))
    relay = RelayFalso()
    assert _volta(svc, relay) == {id: "enviada"}
    ((texto, ident, agente),) = relay.enviados
    assert (ident, agente) == (f"fase-{id}-spike-1", "Esteira")
    assert "# Esteira" in texto and '"fase": "spike"' in texto and '"achado"' in texto
    assert _reserva(svc, f"fase:{id}:spike:1") == ("reservada", 0.5, None)


def test_resposta_boa_passa_avanca_e_liquida(svc):
    id, relay = _demanda(svc), RelayFalso()
    _volta(svc, relay)
    relay.responder(ACHADO)
    assert _volta(svc, relay, AGORA + timedelta(minutes=10)) == {id: "spec"}
    d = svc.get_demand(id)
    assert d.phase == Phase.SPEC and d.artefacts["achado"] == ACHADO["achado"]
    assert _reserva(svc, f"fase:{id}:spike:1") == ("liquidada", 0.5, 0.0)
    (ev,) = evidencias.da_demanda(svc.db_path, id)
    assert ev["passa"] and ev["dados"]["artefato"] == ACHADO
    # a mesma volta seguinte já manda a SPEC
    assert _volta(svc, relay, AGORA + timedelta(minutes=20)) == {id: "enviada"}
    assert relay.enviados[-1][1] == f"fase-{id}-spec-1"


def test_spec_na_correcao_direta_grava_o_teste(svc):
    id, relay = _demanda(svc, Phase.SPEC, trilha="correcao_direta"), RelayFalso()
    _volta(svc, relay)
    teste = {"teste": "tests/test_x.py::test_y", "comando": "pytest tests/test_x.py"}
    relay.responder({**PLANO, "teste_reproducao": teste, "triagem": {"trilha": "completa"}})
    assert _volta(svc, relay) == {id: "dev"}
    d = svc.get_demand(id)
    assert d.artefacts["teste_reproducao"] == teste and d.artefacts["triagem"]["trilha"] == "correcao_direta"


def test_resposta_ruim_devolve_com_nova_geracao(svc):
    id, relay = _demanda(svc), RelayFalso()
    _volta(svc, relay)
    relay.responder({"achado": {"resumo": "cai"}})
    assert _volta(svc, relay) == {id: "devolvida"}
    assert svc.get_demand(id).phase == Phase.SPIKE
    (ev,) = evidencias.da_demanda(svc.db_path, id)
    assert not ev["passa"] and any("causa" in m for m in ev["motivos"])
    assert _volta(svc, relay) == {id: "enviada"}
    assert relay.enviados[-1][1] == f"fase-{id}-spike-2"


def test_terceira_devolucao_bloqueia(svc):
    id, relay = _demanda(svc), RelayFalso()
    for n, ruim in enumerate(("sem json nenhum", {"x": 1}, None)):
        _volta(svc, relay)
        relay.responder(ruim or "", status="completed" if ruim else "failed")
        esperado = "blocked" if n == 2 else "devolvida"
        assert _volta(svc, relay) == {id: esperado}
    d = svc.get_demand(id)
    assert d.phase == Phase.BLOCKED and d.blocked_metadata["blocked_by"] == "orquestrador"
    assert "failed" in d.blocked_metadata["waiting_on"]
    assert _volta(svc, relay) == {} and len(relay.enviados) == 3


def test_prazo_de_24h_conta_como_devolucao(svc):
    id, relay = _demanda(svc), RelayFalso()
    _volta(svc, relay)
    assert _volta(svc, relay, AGORA + timedelta(hours=23)) == {}
    assert _volta(svc, relay, AGORA + timedelta(hours=25)) == {id: "devolvida"}


def test_sem_dono_nao_envia(svc):
    id, relay = _demanda(svc), RelayFalso()
    assert _volta(svc, relay, donos=()) == {id: "dono desligado"}
    assert _volta(svc, relay, donos=("Outro",)) == {id: "dono desligado"}
    assert relay.enviados == []
    assert orquestrador.esperando(svc.db_path) == [(id, "dono desligado")]
    _volta(svc, relay)
    assert orquestrador.esperando(svc.db_path) == []


def test_pausado_nao_faz_nada(svc):
    _demanda(svc)
    pausa.pausar(svc.db_path, "teste", AGORA)
    relay = RelayFalso()
    assert _volta(svc, relay) == {} and relay.enviados == []


def test_limite_por_hora_segura_o_envio(svc, monkeypatch):
    monkeypatch.setattr(orquestrador, "LIMITE_POR_HORA", 2)
    ids, relay = [_demanda(svc) for _ in range(3)], RelayFalso()
    assert _volta(svc, relay, disponivel=10) == {ids[0]: "enviada", ids[1]: "enviada", ids[2]: "limite por hora"}
    assert _volta(svc, relay, AGORA + timedelta(minutes=61), disponivel=10)[ids[2]] == "enviada"


def test_sem_orcamento_nao_envia(svc):
    id, relay = _demanda(svc), RelayFalso()
    assert _volta(svc, relay, disponivel=0.1) == {id: "sem orçamento"}
    assert relay.enviados == [] and orquestrador.esperando(svc.db_path) == [(id, "sem orçamento")]


def test_duas_voltas_nao_mandam_duas_vezes(svc):
    id, relay = _demanda(svc), RelayFalso()
    _volta(svc, relay)
    _volta(svc, relay)
    assert len(relay.enviados) == 1


def test_relay_fora_tenta_de_novo_com_a_mesma_geracao_e_reserva(svc):
    id, relay = _demanda(svc), RelayFalso()
    relay.falhar = True
    assert _volta(svc, relay) == {id: "relay fora"}
    relay.falhar = False
    assert _volta(svc, relay) == {id: "enviada"}
    assert relay.enviados[0][1] == f"fase-{id}-spike-1"
    assert _reserva(svc, f"fase:{id}:spike:1")[0] == "reservada"


def test_lease_de_outra_volta_segura(svc):
    from core.nucleo.execucoes import Execucoes
    id, relay = _demanda(svc), RelayFalso()
    _volta(svc, relay)
    relay.responder(ACHADO)
    ex = Execucoes(svc.db_path)
    assert ex.tomar("outra-volta", AGORA, tipos={orquestrador.TIPO}) is not None
    assert _volta(svc, relay) == {}
    assert svc.get_demand(id).phase == Phase.SPIKE


def test_dev_espera_executor(svc):
    id, relay = _demanda(svc, Phase.SPEC), RelayFalso()
    _volta(svc, relay)
    relay.responder(PLANO)
    assert _volta(svc, relay) == {id: "dev"}
    assert _volta(svc, relay) == {} and len(relay.enviados) == 1


def test_primeiro_json():
    assert orquestrador.primeiro_json('texto {"a": {"b": 1}} e {"c": 2}') == {"a": {"b": 1}}
    assert orquestrador.primeiro_json("```json\n[1]\n```\n{\"x\": 1}") == {"x": 1}
    assert orquestrador.primeiro_json("nada") is None


def test_pedido_cabe_no_relay(svc):
    id = _demanda(svc)
    svc.update_artefact(id, "achado", {"resumo": "x" * 20_000})
    texto = orquestrador.pedido(svc.get_demand(id))
    assert len(texto) <= orquestrador.MAX_PEDIDO and "cortados" in texto


def test_com_repositorio_o_portao_confere_as_citacoes(svc, tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    (repo / "core").mkdir(parents=True)
    (repo / "core" / "x.py").write_text("a\nb\n", encoding="utf-8")
    monkeypatch.setenv("HUGGSOS_REPO", str(repo))
    id, relay = _demanda(svc), RelayFalso()
    _volta(svc, relay)
    relay.responder(ACHADO)  # sem caminho:linha
    assert _volta(svc, relay) == {id: "devolvida"}
    (ev,) = evidencias.da_demanda(svc.db_path, id)
    assert any("caminho:linha" in m for m in ev["motivos"])
    _volta(svc, relay)
    citado = {"achado": {**ACHADO["achado"], "evidencia": f"core/x.py:2; {EVIDENCIA}"}}
    relay.responder(citado)
    assert _volta(svc, relay) == {id: "spec"}
