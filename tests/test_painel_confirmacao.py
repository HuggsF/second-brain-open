"""Painel: abrir e responder a confirmação pelo link que o despachante mandou."""
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from starlette.testclient import TestClient

from config import settings
from core.confirmacoes import CodigoVencido, Confirmacoes, versao
from core.demand_lifecycle import DemandLifecycleService, Phase
from core.eventos import Eventos
from core.geracao import ligacao

PENDENTE = {"produto": "portal", "t1": False, "t2": False, "t3": False, "t4": False,
            "trilha_sugerida": "operacional", "atividade": "Operação", "faixa": "A",
            "criterios_de_aceite": ["feito"], "mais_de_uma_sprint": False, "justificativa": "simples"}


class PainelConfirmacaoTests(unittest.TestCase):
    def setUp(self):
        from backend import painel_api
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.banco = self.base / "runtime" / "demands.db"
        for alvo, nome, valor in (
            (settings, "demands_db", self.banco),
            (ligacao, "caminho_produtos", lambda perfil=None: self.base / "perfil" / "produtos.yaml"),
        ):
            troca = mock.patch.object(alvo, nome, valor)
            troca.start()
            self.addCleanup(troca.stop)
        self.svc = DemandLifecycleService(self.banco)
        self.d = self.svc.create_demand("Coletor fictício", tags=None)
        self.svc.update_artefact(self.d.id, "triagem", PENDENTE)
        self.cf = Confirmacoes(self.banco)
        gravada = self.svc.get_demand(self.d.id).artefacts["triagem"]
        self.codigo = self.cf.pedir(self.d.id, "triagem", 1, versao(gravada), datetime.now(timezone.utc))
        self.client = TestClient(painel_api.criar_app(web_dir=self.base / "web"))

    def _url(self, codigo=None):
        return f"/api/confirmacoes/{codigo or self.codigo}"

    def _responder(self, corpo, codigo=None):
        return self.client.post(self._url(codigo), json=corpo)

    def test_abrir_mostra_triagem_e_caminho(self):
        r = self.client.get(self._url())
        self.assertEqual(r.status_code, 200)
        dados = r.json()
        self.assertEqual(dados["tipo"], "triagem")
        self.assertEqual(dados["demanda"]["id"], self.d.id)
        self.assertEqual(dados["triagem"]["trilha_sugerida"], "operacional")
        self.assertTrue(dados["caminho"])
        self.assertIn("expira", dados)

    def test_aprovar_leva_para_spike_e_registra_eventos(self):
        r = self._responder({"resposta": "aprovada"})
        self.assertEqual(r.status_code, 200, r.text)
        d = self.svc.get_demand(self.d.id)
        self.assertEqual(d.phase, Phase.SPIKE)
        triagem = d.artefacts["triagem"]
        self.assertEqual((triagem["trilha"], triagem["aprovada_por"]), ("operacional", "mantenedor"))
        self.assertEqual(d.agent_history[-1]["agent_id"], "painel:mantenedor:local@exemplo.test")
        tipos = [(e.tipo, e.quem) for e in Eventos(self.banco).pendentes("teste")]
        self.assertEqual(tipos, [("confirmacao.respondida", "painel:mantenedor:local@exemplo.test"), ("fase.mudou", "painel:mantenedor:local@exemplo.test")])

    def test_aprovada_por_vem_do_papel_da_identidade(self):
        from backend import painel_api
        from core.acesso import Identidade
        cliente = TestClient(painel_api.criar_app(
            web_dir=self.base / "web", identificador=lambda t: Identidade("outra@exemplo.test", "mantenedor")))
        r = cliente.post(self._url(), json={"resposta": "aprovada"})
        self.assertEqual(r.status_code, 200, r.text)
        d = self.svc.get_demand(self.d.id)
        self.assertEqual(d.artefacts["triagem"]["aprovada_por"], "mantenedor")
        self.assertEqual(d.agent_history[-1]["agent_id"], "painel:mantenedor:outra@exemplo.test")

    def test_colaboradora_nao_responde_confirmacao(self):
        from backend import painel_api
        from core.acesso import Identidade
        cliente = TestClient(painel_api.criar_app(
            web_dir=self.base / "web", identificador=lambda t: Identidade("pessoa@exemplo.test", "colaboradora")))
        self.assertEqual(cliente.get(self._url()).status_code, 403)
        r = cliente.post(self._url(), json={"resposta": "aprovada"})
        self.assertEqual((r.status_code, r.json()), (403, {"erro": "sem acesso"}))
        self.assertFalse(self.svc.get_demand(self.d.id).artefacts["triagem"].get("aprovada_por"))

    def test_trocar_trilha_na_aprovacao(self):
        r = self._responder({"resposta": "aprovada", "trilha": "leve"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(self.svc.get_demand(self.d.id).artefacts["triagem"]["trilha"], "leve")

    def test_trilha_desconhecida_400_sem_consumir(self):
        self.assertEqual(self._responder({"resposta": "aprovada", "trilha": "lua"}).status_code, 400)
        self.assertEqual(self.client.get(self._url()).status_code, 200)

    def test_segunda_resposta_410(self):
        self.assertEqual(self._responder({"resposta": "aprovada"}).status_code, 200)
        self.assertEqual(self._responder({"resposta": "aprovada"}).status_code, 410)
        self.assertEqual(self.client.get(self._url()).status_code, 410)

    def test_vencido_410_sem_dados_da_demanda(self):
        depois = datetime.now(timezone.utc) + timedelta(hours=49)
        with mock.patch("backend.painel_api._agora", lambda: depois):
            r = self.client.get(self._url())
        self.assertEqual(r.status_code, 410)
        self.assertNotIn("Coletor", r.text)

    def test_triagem_trocada_409(self):
        self.svc.update_artefact(self.d.id, "triagem", {**PENDENTE, "justificativa": "outra"})
        self.assertEqual(self.client.get(self._url()).status_code, 409)
        self.assertEqual(self._responder({"resposta": "aprovada"}).status_code, 409)
        self.assertIsNone(self.cf.abrir(self.codigo, datetime.now(timezone.utc)).resposta)

    def test_triagem_aprovada_por_outro_caminho_410(self):
        gravada = self.svc.get_demand(self.d.id).artefacts["triagem"]
        self.svc.update_artefact(self.d.id, "triagem", {**gravada, "trilha": "operacional", "aprovada_por": "mantenedor"})
        self.assertEqual(self.client.get(self._url()).status_code, 410)
        self.assertEqual(self._responder({"resposta": "aprovada"}).status_code, 410)

    def test_falha_ao_gravar_devolve_o_link(self):
        with mock.patch.object(DemandLifecycleService, "update_artefact", side_effect=RuntimeError("banco ocupado")):
            client = TestClient(self.client.app, raise_server_exceptions=False)
            self.assertEqual(client.post(self._url(), json={"resposta": "aprovada"}).status_code, 500)
        self.assertEqual(self.client.get(self._url()).status_code, 200)
        self.assertEqual(self._responder({"resposta": "aprovada"}).status_code, 200)

    def test_codigo_desconhecido_404(self):
        for codigo in ("A" * 43, "curto", "x" * 300):
            self.assertEqual(self.client.get(self._url(codigo)).status_code, 404)

    def test_devolver_exige_motivo_400(self):
        self.assertEqual(self._responder({"resposta": "devolvida"}).status_code, 400)
        r = self._responder({"resposta": "devolvida", "motivo": "falta critério"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(self.svc.get_demand(self.d.id).phase, Phase.INTAKE)
        with self.assertRaises(CodigoVencido):
            self.cf.abrir(self.codigo, datetime.now(timezone.utc))

    def test_sem_json_415(self):
        self.assertEqual(self.client.post(self._url(), content="x").status_code, 415)


    def _acao_parada(self):
        from core.nucleo import motor
        from core.nucleo.execucoes import Execucoes
        agora = datetime.now(timezone.utc)
        exs = Execucoes(self.banco)
        eid = exs.criar("teste", agora, demanda=self.d.id)
        exs.tomar("a", agora)
        motor.rodar(self.banco, eid, "a", [motor.Passo("enviar", lambda cp: motor.Resultado(), pede_aprovacao=True,
                                                       descricao="mandar o resumo ao fornecedor")], 1.0)
        from core.nucleo.outbox import Outbox
        aid = Outbox(self.banco).listar()[0].dados["aprovacao_id"]
        return eid, self.cf.armar(aid, agora)

    def test_acao_abre_e_aprovada_religa_a_execucao(self):
        eid, codigo = self._acao_parada()
        dados = self.client.get(self._url(codigo)).json()
        self.assertEqual(dados["tipo"], "acao")
        self.assertIn("mandar o resumo ao fornecedor", dados["descricao"])
        self.assertEqual(dados["execucao_id"], eid)
        self.assertEqual(self._responder({"resposta": "devolvida", "motivo": "x"}, codigo).status_code, 400)
        r = self._responder({"resposta": "aprovada"}, codigo)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["execucao"], "em_execucao")
        self.assertEqual(self._responder({"resposta": "aprovada"}, codigo).status_code, 410)

    def test_acao_recusada_encerra(self):
        eid, codigo = self._acao_parada()
        r = self._responder({"resposta": "recusada"}, codigo)
        self.assertEqual(r.json()["execucao"], "recusada")

    def test_acao_cuja_execucao_ja_saiu_devolve_o_link(self):
        from core.nucleo.execucoes import Estado, Execucoes
        eid, codigo = self._acao_parada()
        Execucoes(self.banco).mudar(eid, Estado.EXPIRADA, "sistema", datetime.now(timezone.utc))
        self.assertEqual(self.client.get(self._url(codigo)).status_code, 410)
        self.assertEqual(self._responder({"resposta": "aprovada"}, codigo).status_code, 410)


if __name__ == "__main__":
    unittest.main()
