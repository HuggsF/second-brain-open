"""API do painel HuggsOS: fichas de projeto e quadro de demandas por fase (aba Projetos)."""
import json
import shutil
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from starlette.testclient import TestClient

from config import settings
from core import ficha
from core.demand_lifecycle import DemandLifecycleService, Phase
from core.geracao import ligacao

RAIZ = Path(__file__).resolve().parent.parent
AUDITORIA = """---
etapa: desenho
data: 2026-11-20
veredito: verde
criterio: "Desenho revisado"
evidencia: cli.py
---
# Auditoria fictícia
Tudo certo.
"""
TRIAGEM = {"produto": "portal", "t1": False, "t2": False, "t3": False, "t4": False,
           "trilha": "operacional", "atividade": "Operação", "faixa": "A",
           "criterios_de_aceite": ["feito"], "mais_de_uma_sprint": False, "justificativa": "simples",
           "aprovada_por": "gestor-demandas"}


class PainelProjetosTests(unittest.TestCase):
    def setUp(self):
        from backend import painel_api
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.fichas = self.base / "fichas"
        shutil.copytree(RAIZ / "fichas" / "_modelos", self.fichas / "_modelos")
        ficha.criar(self.fichas, "portal", "Portal fictício", "pequeno", date(2026, 11, 24))
        auditorias = self.fichas / "portal" / "06-auditorias"
        auditorias.mkdir()
        (auditorias / "_secao.md").write_text("---\nsecao: 6\norigem: teste\naplica: sim\n---\n# Auditorias\n",
                                              encoding="utf-8")
        (auditorias / "2026-11-20-desenho.md").write_text(AUDITORIA, encoding="utf-8")
        (self.base / "segredo").mkdir()
        (self.base / "segredo" / "ficha.md").write_text("---\nslug: segredo\n---\n", encoding="utf-8")
        self.banco = self.base / "runtime" / "demands.db"
        for alvo, nome, valor in (
            (settings, "fichas_dir", self.fichas),
            (settings, "demands_db", self.banco),
            (ligacao, "caminho_produtos", lambda perfil=None: self.base / "perfil" / "produtos.yaml"),
        ):
            troca = mock.patch.object(alvo, nome, valor)
            troca.start()
            self.addCleanup(troca.stop)
        self.svc = DemandLifecycleService(self.banco)
        self.d1 = self.svc.create_demand("Coletor fictício", tags=None)
        self._classificar(self.d1.id, {"projeto": "portal"})
        self.d2 = self.svc.create_demand("Sem projeto")
        self.client = TestClient(painel_api.criar_app(web_dir=self.base / "web"))

    def _classificar(self, did, valor):
        import sqlite3
        with sqlite3.connect(self.banco) as conn:
            conn.execute("UPDATE demands SET classification = ? WHERE id = ?", (json.dumps(valor), did))

    def _triar(self, did):
        self.svc.update_artefact(did, "triagem", TRIAGEM)

    # -- projetos ---------------------------------------------------------------

    def test_lista_projetos_com_contagem_por_fase(self):
        dados = self.client.get("/api/projetos").json()
        self.assertEqual([p["slug"] for p in dados["projetos"]], ["portal"])
        p = dados["projetos"][0]
        self.assertEqual(p["nome"], "Portal fictício")
        self.assertEqual(p["porte"], "pequeno")
        self.assertEqual(p["situacao"], "verde")
        self.assertEqual(p["ultima_auditoria"], "2026-11-20")
        self.assertIsInstance(p["problemas"], int)
        self.assertEqual(p["fases"]["intake"], 1)
        self.assertEqual(sum(p["fases"].values()), 1)

    def test_detalhe_do_projeto(self):
        dados = self.client.get("/api/projetos/portal").json()
        self.assertEqual(dados["slug"], "portal")
        self.assertIn("Portal fictício", dados["resumo"])
        numeros = [s["numero"] for s in dados["secoes"]]
        self.assertIn(1, numeros)
        self.assertTrue(all("situacao" in s and "presente" in s for s in dados["secoes"]))
        self.assertEqual(dados["auditorias"][0]["data"], "2026-11-20")
        self.assertEqual(dados["auditorias"][0]["veredito"], "verde")
        self.assertIn("Tudo certo.", dados["auditorias"][0]["texto"])
        self.assertIsInstance(dados["adrs"], list)
        self.assertIsInstance(dados["problemas"], list)

    def test_detalhe_traz_adrs_com_titulo_e_status(self):
        (self.fichas / "portal" / "04-decisoes" / "ADR-001-x.md").write_text(
            "---\nid: ADR-001\nstatus: aceito\ndata: 2026-11-24\n---\n# Usar texto puro\n\n"
            "## Opções consideradas\n\n1. a\n", encoding="utf-8")
        adrs = self.client.get("/api/projetos/portal").json()["adrs"]
        self.assertIn({"id": "ADR-001", "titulo": "Usar texto puro", "status": "aceito", "data": "2026-11-24"},
                      [{k: a[k] for k in ("id", "titulo", "status", "data")} for a in adrs])

    def test_slug_fora_das_fichas_da_404(self):
        for slug in ("..", "../segredo", "..%2Fsegredo", "_modelos", "nao-existe", "Portal"):
            resposta = self.client.get(f"/api/projetos/{slug}")
            self.assertEqual(resposta.status_code, 404, slug)

    # -- demandas ---------------------------------------------------------------

    def test_demandas_agrupadas_por_fase(self):
        dados = self.client.get("/api/demandas").json()
        self.assertEqual(list(dados["fases"]), [f.value for f in Phase])
        ids = [d["id"] for d in dados["fases"]["intake"]]
        self.assertEqual(sorted(ids), sorted([self.d1.id, self.d2.id]))
        cartao = next(d for d in dados["fases"]["intake"] if d["id"] == self.d1.id)
        for campo in ("titulo", "fase", "dias", "selo", "bloqueada", "projeto"):
            self.assertIn(campo, cartao)
        self.assertEqual(cartao["projeto"], "portal")
        self.assertEqual(cartao["selo"], "green")
        self.assertFalse(cartao["bloqueada"])

    def test_atuacao_diz_quem_esta_com_a_demanda(self):
        from backend.painel_api import atuacao
        self.assertEqual(atuacao("intake", None, None)["quem"], "você")
        self.assertEqual(atuacao("spike", None, None), {"quem": "Esteira", "faz": "na fila", "desde": ""})
        self.assertEqual(atuacao("spike", None, ("dono desligado", "t1")),
                         {"quem": "ninguém", "faz": "dono desligado", "desde": "t1"})
        self.assertEqual(atuacao("spec", ("fase", "em_execucao", "t2"), ("dono desligado", "t1")),
                         {"quem": "Esteira", "faz": "trabalhando", "desde": "t2"})
        self.assertEqual(atuacao("spike", ("fase", "aguardando_aprovacao", "t3"), None)["faz"],
                         "esperando sua aprovação")
        self.assertEqual(atuacao("dev", None, None), {"quem": "ninguém", "faz": "espera executor", "desde": ""})
        self.assertEqual(atuacao("review", None, None)["quem"], "você")
        self.assertIsNone(atuacao("done", None, None))

    def test_cartao_traz_a_espera_do_orquestrador(self):
        from core.nucleo import banco
        self._triar(self.d1.id)
        self.client.post(f"/api/demandas/{self.d1.id}/fase", json={"fase": "spike", "motivo": "começar"})
        banco.preparar(self.banco)
        c = banco.conectar(self.banco)
        with c:
            c.execute("INSERT INTO orquestrador_espera (demanda, motivo, quando) VALUES (?, ?, ?)",
                      (self.d1.id, "sem orçamento", "2026-12-04T10:00:00+00:00"))
        c.close()
        fases = self.client.get("/api/demandas").json()["fases"]
        (cartao,) = [x for x in fases["spike"] if x["id"] == self.d1.id]
        self.assertEqual(cartao["atuacao"], {"quem": "ninguém", "faz": "sem orçamento",
                                             "desde": "2026-12-04T10:00:00+00:00"})
        (outro,) = [x for x in fases["intake"] if x["id"] == self.d2.id]
        self.assertEqual(outro["atuacao"]["quem"], "você")

    def test_filtro_por_projeto_e_fase(self):
        dados = self.client.get("/api/demandas", params={"projeto": "portal"}).json()
        self.assertEqual([d["id"] for d in dados["fases"]["intake"]], [self.d1.id])
        dados = self.client.get("/api/demandas", params={"fase": "dev"}).json()
        self.assertEqual(sum(len(v) for v in dados["fases"].values()), 0)
        self.assertEqual(self.client.get("/api/demandas", params={"fase": "xyz"}).status_code, 400)

    def test_triagem_manda_no_projeto(self):
        self._triar(self.d2.id)
        dados = self.client.get("/api/demandas", params={"projeto": "portal"}).json()
        self.assertEqual(sorted(d["id"] for d in dados["fases"]["intake"]), sorted([self.d1.id, self.d2.id]))

    def test_caminho_sem_triagem(self):
        dados = self.client.get(f"/api/demandas/{self.d1.id}").json()
        self.assertEqual(dados["triagem"], {"estado": "ausente", "trilha": "", "aprovada_por": ""})
        caminho = dados["caminho"]
        self.assertEqual([(p["de"], p["para"]) for p in caminho],
                         [("intake", "spike"), ("spike", "spec"), ("spec", "dev"), ("dev", "review"), ("review", "done")])
        self.assertEqual(caminho[0]["estado"], "atual")
        self.assertEqual(caminho[0]["falta"], ["triagem aprovada"])
        self.assertEqual(caminho[1]["estado"], "adiante")
        self.assertIsNone(caminho[1]["exige"])  # quem define é a triagem

    def test_caminho_com_triagem_marca_o_que_ja_passou(self):
        self._triar(self.d1.id)
        self.svc.transition(self.d1.id, Phase.SPIKE)
        dados = self.client.get(f"/api/demandas/{self.d1.id}").json()
        self.assertEqual(dados["triagem"]["estado"], "aprovada")
        self.assertEqual(dados["triagem"]["trilha"], "operacional")
        caminho = dados["caminho"]
        self.assertEqual([p["estado"] for p in caminho], ["passou", "atual", "adiante", "adiante", "adiante"])
        self.assertEqual(caminho[1]["exige"], [])
        self.assertEqual(caminho[4]["exige"], ["evidência de que funciona"])
        self.assertEqual(caminho[4]["falta"], ["evidência de que funciona"])

    def test_detalhe_da_demanda(self):
        dados = self.client.get(f"/api/demandas/{self.d1.id}").json()
        self.assertEqual(dados["id"], self.d1.id)
        self.assertEqual(dados["destinos"], ["spike"])
        self.assertIn("triagem aprovada", dados["pendencias"])
        self.assertTrue(dados["pode_cancelar"])
        self.assertFalse(dados["pode_bloquear"])
        self.assertEqual(self.client.get("/api/demandas/DEM-999").status_code, 404)

    def test_mudar_fase_respeita_o_portao(self):
        url = f"/api/demandas/{self.d1.id}/fase"
        resposta = self.client.post(url, json={"fase": "spike", "motivo": "começar"})
        self.assertEqual(resposta.status_code, 422)
        self.assertIn("triagem aprovada", resposta.json()["faltando"])
        self._triar(self.d1.id)
        resposta = self.client.post(url, json={"fase": "spike", "motivo": "começar"})
        self.assertEqual(resposta.status_code, 200, resposta.text)
        self.assertEqual(resposta.json()["fase"], "spike")
        historico = self.svc.get_demand(self.d1.id).agent_history
        self.assertEqual(historico[-1]["agent_id"], "painel:mantenedor:local@exemplo.test")

    def test_mudar_fase_recusas(self):
        url = f"/api/demandas/{self.d1.id}/fase"
        self.assertEqual(self.client.post(url, content='{"fase":"spike"}',
                                          headers={"Content-Type": "text/plain"}).status_code, 415)
        self.assertEqual(self.client.post(url, json={"fase": "done"}).status_code, 409)
        self.assertEqual(self.client.post(url, json={"fase": "xyz"}).status_code, 400)
        self.assertEqual(self.client.post("/api/demandas/DEM-999/fase", json={"fase": "spike"}).status_code, 404)

    def test_bloquear_desbloquear_e_cancelar(self):
        self._triar(self.d1.id)
        self.svc.transition(self.d1.id, Phase.SPIKE)
        base = f"/api/demandas/{self.d1.id}"
        self.assertEqual(self.client.post(f"{base}/bloquear", json={"motivo": " "}).status_code, 400)
        resposta = self.client.post(f"{base}/bloquear", json={"motivo": "esperando a VPS"})
        self.assertEqual(resposta.status_code, 200, resposta.text)
        self.assertEqual(resposta.json()["fase"], "blocked")
        cartao = self.client.get("/api/demandas").json()["fases"]["blocked"][0]
        self.assertTrue(cartao["bloqueada"])
        self.assertEqual(cartao["aguardando"], "esperando a VPS")
        self.assertEqual(self.client.post(f"{base}/bloquear", json={"motivo": "de novo"}).status_code, 409)
        resposta = self.client.post(f"{base}/desbloquear", json={"motivo": "VPS no ar"})
        self.assertEqual(resposta.json()["fase"], "spike")
        resposta = self.client.post(f"{base}/cancelar", json={"motivo": "desisti"})
        self.assertEqual(resposta.json()["fase"], "cancelled")
        self.assertEqual(self.client.post(f"{base}/cancelar", json={"motivo": "outra vez"}).status_code, 409)

    def test_acoes_recusas(self):
        for acao in ("bloquear", "desbloquear", "cancelar"):
            url = f"/api/demandas/{self.d1.id}/{acao}"
            self.assertEqual(self.client.post(url, content="x", headers={"Content-Type": "text/plain"}).status_code,
                             415, acao)
            self.assertEqual(self.client.post(url, json={}).status_code, 400, acao)
            self.assertEqual(self.client.post(f"/api/demandas/DEM-999/{acao}", json={"motivo": "m"}).status_code,
                             404, acao)


if __name__ == "__main__":
    unittest.main()
