"""Agente ReAct com cliente falso: pensa, usa ferramenta pela política, para no envio e conclui depois do ok."""
import json
from dataclasses import dataclass
from datetime import datetime, timezone

import pytest

from core.agente.react import Agente, Ferramenta, resposta
from core.nucleo import motor
from core.nucleo.execucoes import Estado, Execucoes
from core.nucleo.outbox import Outbox
from core.policy.classes import ToolClass

T0 = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)


@dataclass
class Feito:
    text: str
    tokens_in: int = 1
    tokens_out: int = 1
    ms: int = 1
    model: str = "falso"


class ClienteFalso:
    def __init__(self, decisoes):
        self.decisoes = list(decisoes)
        self.vistos = []

    def chat(self, model, system, user, schema):
        self.vistos.append((system, json.loads(user)))
        d = self.decisoes.pop(0)
        return Feito(json.dumps({"pensamento": "", "ferramenta": "", "argumentos": "{}", "resposta": "", **d}))


def _usar(nome, **args):
    return {"acao": "usar", "ferramenta": nome, "argumentos": json.dumps(args)}


def _rodar(tmp_path, agente, id=None, dono="a"):
    db = tmp_path / "d.db"
    exs = Execucoes(db)
    if id is None:
        id = exs.criar("react", T0, demanda="DEM-1")
    exs.tomar(dono, T0, id=id)
    return db, id, motor.rodar(db, id, dono, agente.proximo, 1.0, agora=lambda: T0)


def _ferramentas(buscas):
    return [Ferramenta("buscar", ToolClass.READ, "busca nas notas",
                       executar=lambda a: buscas.append(a) or {"trechos": ["o backup roda às 3h"]}),
            Ferramenta("avisar", ToolClass.EXTERNAL_SEND, "manda mensagem ao mantenedor", efeito="mensagem.telegram")]


def test_pensa_busca_e_responde(tmp_path):
    buscas = []
    cliente = ClienteFalso([_usar("buscar", pergunta="backup"), {"acao": "responder", "resposta": "às 3h"}])
    agente = Agente("quando roda o backup?", _ferramentas(buscas), cliente, "m")
    db, id, ex = _rodar(tmp_path, agente)
    assert ex.estado == Estado.CONCLUIDA and resposta(ex.checkpoint) == "às 3h"
    assert buscas == [{"pergunta": "backup"}]
    sistema, usuario = cliente.vistos[1]
    assert "quando roda o backup?" in sistema and "buscar (READ)" in sistema
    assert usuario["historico"][0]["observacao"] == {"trechos": ["o backup roda às 3h"]}


def test_envio_externo_para_e_conclui_depois_do_ok(tmp_path):
    """Portão da Fase 5: a execução pausa, o mantenedor aprova e ela termina."""
    cliente = ClienteFalso([_usar("avisar", texto="backup ok"), {"acao": "responder", "resposta": "avisado"}])
    agente = Agente("avise que o backup rodou", _ferramentas([]), cliente, "m")
    db, id, ex = _rodar(tmp_path, agente)
    assert ex.estado == Estado.AGUARDANDO_APROVACAO
    assert [i.efeito for i in Outbox(db).listar()] == ["aviso.telegram"]  # só o pedido de ok
    motor.responder(db, id, "aprovada", "painel:hugo", T0)
    db, id, ex = _rodar(tmp_path, agente, id=id, dono="b")
    assert ex.estado == Estado.CONCLUIDA and resposta(ex.checkpoint) == "avisado"
    envios = [i for i in Outbox(db).listar() if i.efeito == "mensagem.telegram"]
    assert [i.dados for i in envios] == [{"texto": "backup ok"}]
    assert len(cliente.vistos) == 2  # o pensamento da volta 0 não foi pedido de novo


def test_ferramenta_desconhecida_e_argumento_ruim_viram_observacao(tmp_path):
    cliente = ClienteFalso([_usar("apagar_tudo"), {"acao": "usar", "ferramenta": "buscar", "argumentos": "{x"},
                            {"acao": "responder", "resposta": "não sei"}])
    db, id, ex = _rodar(tmp_path, Agente("x", _ferramentas([]), cliente, "m"))
    h = ex.checkpoint["historico"]
    assert "não existe" in h[0]["observacao"]["erro"] and "JSON" in h[1]["observacao"]["erro"]
    assert ex.estado == Estado.CONCLUIDA


def test_ferramenta_paga_acima_do_limite_pede_ok(tmp_path):
    cara = Ferramenta("traduzir", ToolClass.PAID, "tradução paga", executar=lambda a: {"ok": 1},
                      custo_estimado=lambda a: 0.2)
    cliente = ClienteFalso([_usar("traduzir")])
    db, id, ex = _rodar(tmp_path, Agente("x", [cara], cliente, "m", limite_automatico_usd=0.1))
    assert ex.estado == Estado.AGUARDANDO_APROVACAO and "traduzir" in ex.motivo + str(Outbox(db).listar()[0].dados)


def test_limite_de_voltas(tmp_path):
    cliente = ClienteFalso([_usar("buscar")] * 3)
    db, id, ex = _rodar(tmp_path, Agente("x", _ferramentas([]), cliente, "m", max_voltas=2))
    assert ex.estado == Estado.FALHOU and "limite" in ex.motivo


def test_modelo_fora_do_esquema_falha_sem_repetir(tmp_path):
    class Quebrado:
        def chat(self, *a):
            return Feito("não é json")
    db, id, ex = _rodar(tmp_path, Agente("x", [], Quebrado(), "m"))
    assert ex.estado == Estado.FALHOU


def test_painel_responde_e_mata_o_link(tmp_path):
    from core.confirmacoes import CodigoVencido, Confirmacoes
    cliente = ClienteFalso([_usar("avisar", texto="a")])
    db, id, ex = _rodar(tmp_path, Agente("x", _ferramentas([]), cliente, "m"))
    aid = Outbox(db).listar()[0].dados["aprovacao_id"]
    codigo = Confirmacoes(db).armar(aid, T0)
    motor.responder(db, id, "recusada", "painel:hugo", T0)
    with pytest.raises(CodigoVencido):
        Confirmacoes(db).abrir(codigo, T0)
    assert Confirmacoes(db).situacao(aid)[0] == "recusada"


class ClienteLocal(ClienteFalso):
    """Modelo local: recebe o esquema com argumentos como objeto e devolve objeto."""

    def chat(self, model, system, user, schema):
        self.esquema = schema
        d = self.decisoes.pop(0)
        return Feito(json.dumps({"pensamento": "", "ferramenta": "", "argumentos": {}, "resposta": "", **d}))


def test_modelo_local_usa_argumentos_como_objeto(tmp_path):
    from core.agente.react import ESQUEMA_LOCAL
    buscas = []
    cliente = ClienteLocal([{"acao": "usar", "ferramenta": "buscar", "argumentos": {"pergunta": "backup"}},
                            {"acao": "responder", "resposta": "às 3h"}])
    agente = Agente("quando roda o backup?", _ferramentas(buscas), cliente, "m", esquema=ESQUEMA_LOCAL)
    _, _, ex = _rodar(tmp_path, agente)
    assert ex.estado is Estado.CONCLUIDA
    assert buscas == [{"pergunta": "backup"}]
    assert ex.checkpoint["historico"][0]["argumentos"] == '{"pergunta": "backup"}'  # o painel mostra texto
    assert cliente.esquema["properties"]["argumentos"] == {"type": "object"}


def test_segundo_envio_na_mesma_execucao_nao_pede_ok_nem_sai(tmp_path):
    """O modelo local repetia o aviso depois de enviado; pedir o mesmo envio de novo vira a resposta final."""
    cliente = ClienteFalso([_usar("avisar", texto="resumo"), _usar("avisar", texto="resumo de novo")])
    agente = Agente("avise o resumo", _ferramentas([]), cliente, "m")
    db, id, ex = _rodar(tmp_path, agente)
    motor.responder(db, id, "aprovada", "painel:hugo", T0)
    db, id, ex = _rodar(tmp_path, agente, id=id, dono="b")
    assert ex.estado == Estado.CONCLUIDA
    historico = ex.checkpoint["historico"]
    assert historico[0]["observacao"]["enviado"] is True
    assert historico[1]["acao"] == "responder"  # pedir o mesmo envio de novo encerra a execução
    assert resposta(ex.checkpoint) == "Mensagem posta na fila de envio ao mantenedor."
    assert len(cliente.vistos) == 2
    assert [i.dados for i in Outbox(db).listar() if i.efeito == "mensagem.telegram"] == [{"texto": "resumo"}]
    assert [i.efeito for i in Outbox(db).listar()].count("aviso.telegram") == 1



@pytest.mark.parametrize("obs", [{"enviado": True}, {"enfileirado": "mensagem.telegram"}])  # o segundo é de antes da guarda
def test_envio_repetido_gravado_no_checkpoint_nao_pede_ok(obs):
    agente = Agente("x", _ferramentas([]), ClienteFalso([]), "m")
    cp = {"historico": [{"volta": 0, "acao": "usar", "ferramenta": "avisar", "argumentos": '{"texto": "a"}', "observacao": obs},
                        {"volta": 1, "acao": "usar", "ferramenta": "avisar", "argumentos": '{"texto": "b"}'}]}
    passo = agente.proximo(cp)
    assert not passo.pede_aprovacao
    resultado = passo.executar(cp)
    assert "erro" in resultado.checkpoint["historico"][-1]["observacao"] and not resultado.intencoes


def test_esquema_pela_cadeia():
    from types import SimpleNamespace as N
    from core.agente.react import ESQUEMA, ESQUEMA_LOCAL
    from core.agente.servico import esquema_do_perfil
    assert esquema_do_perfil(N(providers=())) is ESQUEMA_LOCAL
    assert esquema_do_perfil(N(providers=(N(kind="ollama"),))) is ESQUEMA_LOCAL
    assert esquema_do_perfil(N(providers=(N(kind="openai_compatible"),))) is ESQUEMA
    with pytest.raises(ValueError):  # o mesmo esquema vai a todos da cadeia: misturar quebra um dos dois
        esquema_do_perfil(N(providers=(N(kind="openai_compatible"), N(kind="ollama"))))
