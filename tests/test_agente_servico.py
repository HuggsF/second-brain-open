"""Executor do agente, painel de execuções e mensagem ao mantenedor: o portão da Fase 5 de ponta a ponta."""
import json
import tempfile
import unittest
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from starlette.testclient import TestClient

from config import settings
from core.agente import servico
from core.agente.react import Agente
from core.budget import BudgetConfig
from core.nucleo.execucoes import Estado, Execucoes
from core.nucleo.outbox import Outbox

AGORA = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)


@dataclass
class Feito:
    text: str


class Cliente:
    def __init__(self, decisoes):
        self.decisoes = list(decisoes)

    def chat(self, model, system, user, schema):
        return Feito(json.dumps({"pensamento": "", "ferramenta": "", "argumentos": "{}", "resposta": "",
                                 **self.decisoes.pop(0)}))


@dataclass
class Status:
    daily_remaining: float
    monthly_remaining: float


class Tracker:
    """Tracker falso: *dia* e *mes* são o que sobra antes dos registros; os registros descontam pelo ts."""

    def __init__(self, dia, mes=100.0, config=None):
        self.dia, self.mes, self.registros = dia, mes, []
        self.config = config or BudgetConfig(por_demanda_usd=100.0, por_agente_dia_usd=100.0)

    def record(self, cost, *, envelope_id, trace_id=None, task=None, sender=None, ts=None):
        self.registros.append((trace_id, cost.actual_usd, ts, task))

    def usd_por_trace(self, trace_ids):
        return {t: u for t, u, _, _ in self.registros if t in trace_ids}

    def status(self):
        hoje, mes = AGORA.strftime("%Y-%m-%d"), AGORA.strftime("%Y-%m")
        return Status(self.dia - sum(u for _, u, ts, _ in self.registros if ts[:10] == hoje),
                      self.mes - sum(u for _, u, ts, _ in self.registros if ts[:7] == mes))


class AgenteServicoTests(unittest.TestCase):
    def setUp(self):
        from backend import painel_api
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.db = self.base / "demands.db"
        troca = mock.patch.object(settings, "demands_db", self.db)
        troca.start()
        self.addCleanup(troca.stop)
        self.buscas = []
        self.ferramentas = servico.ferramentas_padrao(lambda p: self.buscas.append(p) or ["o backup roda às 3h"])
        self.client = TestClient(painel_api.criar_app(web_dir=self.base / "web"))

    def _rodar(self, cliente, tracker=None):
        return servico.rodar_uma(self.db, "teste", lambda obj: Agente(obj, self.ferramentas, cliente, "m"),
                                 tracker or Tracker(1.0), agora=lambda: AGORA)

    def test_portao_pausa_aprova_no_painel_e_termina(self):
        eid = servico.pedir(self.db, "avise que o backup roda às 3h", AGORA)
        cliente = Cliente([{"acao": "usar", "ferramenta": "buscar_notas", "argumentos": '{"pergunta": "backup"}'},
                           {"acao": "usar", "ferramenta": "avisar_mantenedor", "argumentos": '{"texto": "backup às 3h"}'},
                           {"acao": "responder", "resposta": "avisei"}])
        ex = self._rodar(cliente)
        self.assertEqual(ex.estado, Estado.AGUARDANDO_APROVACAO)
        lista = self.client.get("/api/execucoes").json()["execucoes"]
        self.assertEqual((lista[0]["id"], lista[0]["estado"]), (eid, "aguardando_aprovacao"))
        self.assertEqual(lista[0]["objetivo"], "avise que o backup roda às 3h")
        self.assertEqual(lista[0]["historico"][0]["observacao"], {"trechos": ["o backup roda às 3h"]})
        self.assertIsNone(self._rodar(cliente))  # parada não é tomada antes do ok
        self.assertEqual(lista[0]["parado"], "agir:1")
        r = self.client.post(f"/api/execucoes/{eid}/responder", json={"resposta": "aprovada", "passo": "agir:9"})
        self.assertEqual(r.status_code, 409)  # resposta a uma parada que não é a atual
        r = self.client.post(f"/api/execucoes/{eid}/responder", json={"resposta": "aprovada", "passo": "agir:1"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["estado"], "em_execucao")
        ex = self._rodar(cliente)
        self.assertEqual(ex.estado, Estado.CONCLUIDA)
        self.assertEqual(ex.checkpoint["historico"][-1]["resposta"], "avisei")
        envios = [i.dados for i in Outbox(self.db).listar() if i.efeito == servico.EFEITO_MENSAGEM]
        self.assertEqual(envios, [{"texto": "backup às 3h"}])
        self.assertEqual(self.client.post(f"/api/execucoes/{eid}/responder",
                                          json={"resposta": "aprovada", "passo": "agir:1"}).status_code, 409)
        # o aviso do Telegram nunca carregou o texto que o modelo escreveu
        avisos = [i.dados["titulo"] for i in Outbox(self.db).listar() if i.efeito == "aviso.telegram"]
        self.assertTrue(avisos and all("backup às 3h" not in t for t in avisos), avisos)

    def test_responder_recusa_entrada_ruim(self):
        ok = {"resposta": "aprovada", "passo": "agir:0"}
        self.assertEqual(self.client.post("/api/execucoes/x/responder", json=ok).status_code, 404)
        self.assertEqual(self.client.post("/api/execucoes/99/responder", json=ok).status_code, 404)
        self.assertEqual(self.client.post("/api/execucoes/1/responder", json={"resposta": "aprovada"}).status_code, 400)
        self.assertEqual(self.client.post("/api/execucoes/1/responder", json={"resposta": "talvez"}).status_code, 400)

    def test_sem_orcamento_no_perfil_todo_passo_pago_pede_ok(self):
        servico.pedir(self.db, "x", AGORA)
        self.assertEqual(servico.disponivel(self.db, None, AGORA), 0.0)
        ex = servico.rodar_uma(self.db, "t", lambda o: Agente(o, self.ferramentas, Cliente([]), "m"), None,
                               agora=lambda: AGORA)
        self.assertEqual(ex.estado, Estado.AGUARDANDO_APROVACAO)
        self.assertTrue("orçamento" in ex.motivo)

    def test_disponivel_desconta_o_gasto_de_hoje(self):
        servico.pedir(self.db, "x", AGORA)
        cliente = Cliente([{"acao": "responder", "resposta": "ok"}])
        self._rodar(cliente, Tracker(1.0))
        self.assertAlmostEqual(servico.disponivel(self.db, Tracker(1.0), AGORA), 0.99)
        self.assertEqual(servico.disponivel(self.db, Tracker(1.0, 0.0), AGORA), 0.0)

    def test_uma_execucao_nao_passa_do_orcamento_do_dia(self):
        """Achado da revisão: com US$ 0.015 sobrando, seis voltas gastavam 0.06."""
        servico.pedir(self.db, "x", AGORA)
        cliente = Cliente([{"acao": "usar", "ferramenta": "buscar_notas", "argumentos": '{"pergunta": "a"}'}] * 6)
        ex = self._rodar(cliente, Tracker(0.015))
        self.assertEqual(ex.estado, Estado.AGUARDANDO_APROVACAO)
        self.assertIn("orçamento", ex.motivo)
        self.assertLessEqual(servico.gasto_de_hoje(self.db, AGORA), 0.015 + 1e-9)

    def test_orcamento_do_mes_desconta_o_gasto_de_dias_anteriores(self):
        servico.pedir(self.db, "x", datetime(2026, 12, 1, 12, tzinfo=timezone.utc))
        servico.rodar_uma(self.db, "t", lambda o: Agente(o, self.ferramentas, Cliente([{"acao": "responder"}]), "m"),
                          Tracker(1.0), agora=lambda: datetime(2026, 12, 1, 12, tzinfo=timezone.utc))
        self.assertAlmostEqual(servico.disponivel(self.db, Tracker(1.0, 0.5), AGORA), 0.49)

    def _gasto(self, valor, demanda="", tipo=servico.TIPO, quando=AGORA, chave=None):
        """Uma execução com uma reserva liquidada de *valor*."""
        from core.nucleo import banco, reservas
        id = Execucoes(self.db).criar(tipo, quando, demanda=demanda)
        c = banco.conectar(self.db)
        try:
            with c:
                k = chave or f"exec:{id}:p"
                reservas.reservar(c, k, valor, 100.0, quando, id)
                reservas.liquidar(c, k, valor, quando)
        finally:
            c.close()

    def test_sincronizar_grava_uma_vez(self):
        self._gasto(0.01)
        self._gasto(0.02)
        t = Tracker(1.0)
        self.assertEqual(servico.sincronizar_gasto(self.db, t, AGORA), 2)
        self.assertEqual(servico.sincronizar_gasto(self.db, t, AGORA), 0)
        self.assertAlmostEqual(t.status().daily_remaining, 0.97)
        self.assertEqual({r[3] for r in t.registros}, {"agente"})

    def test_sincronizar_com_o_tracker_de_verdade(self):
        from core.budget import BudgetTracker
        self._gasto(0.01)
        t = BudgetTracker(self.base / "budget.db", BudgetConfig(daily_usd=1.0))
        self.addCleanup(t.close)
        self.assertEqual(servico.sincronizar_gasto(self.db, t, AGORA), 1)
        self.assertEqual(servico.sincronizar_gasto(self.db, t, AGORA), 0)
        self.assertAlmostEqual(t.monthly_spent(2026, 12), 0.01)

    def test_tracker_que_falhou_ao_abrir_nao_derruba_o_motor(self):
        from core.budget import FailedBudgetTracker
        self._gasto(0.01)
        self.assertEqual(servico.disponivel(self.db, FailedBudgetTracker(BudgetConfig()), AGORA), 0.0)

    def test_falha_ao_sincronizar_vira_zero(self):
        self._gasto(0.01)
        t = Tracker(1.0)
        t.record = mock.Mock(side_effect=__import__("sqlite3").OperationalError("database is locked"))
        self.assertEqual(servico.disponivel(self.db, t, AGORA), 0.0)

    def test_disponivel_nao_desconta_em_dobro(self):
        self._gasto(0.01)
        self.assertAlmostEqual(servico.disponivel(self.db, Tracker(1.0), AGORA), 0.99)

    def test_teto_por_demanda(self):
        self._gasto(0.45, demanda="DEM-1")
        t = Tracker(1.0, config=BudgetConfig(daily_usd=1.0, por_demanda_usd=0.50, por_agente_dia_usd=100.0))
        self.assertAlmostEqual(servico.disponivel(self.db, t, AGORA, demanda="DEM-1"), 0.05)

    def test_sem_demanda_so_vale_o_teto_do_agente(self):
        self._gasto(0.45, demanda="DEM-1")
        self._gasto(0.20)
        t = Tracker(2.0, config=BudgetConfig(daily_usd=2.0, por_demanda_usd=0.50, por_agente_dia_usd=0.25))
        self.assertAlmostEqual(servico.disponivel(self.db, t, AGORA), 0.0)  # tipo gastou 0.65 hoje
        t2 = Tracker(2.0, config=BudgetConfig(daily_usd=2.0, por_demanda_usd=0.50, por_agente_dia_usd=1.0))
        self.assertAlmostEqual(servico.disponivel(self.db, t2, AGORA), 0.35)

    def test_teto_do_agente_e_por_tipo_e_por_dia(self):
        self._gasto(0.20, tipo="outro")
        self._gasto(0.20, quando=datetime(2026, 12, 2, 12, tzinfo=timezone.utc))
        t = Tracker(2.0, config=BudgetConfig(daily_usd=2.0, por_demanda_usd=0.50, por_agente_dia_usd=0.25))
        self.assertAlmostEqual(servico.disponivel(self.db, t, AGORA), 0.25)

    def test_preco_da_chamada_pela_tabela_do_provedor(self):
        class Spec:
            price = {"input": 1.0, "output": 2.0}

        class Cli:
            last_provider = Spec()

        @dataclass
        class F:
            tokens_in: int = 1000
            tokens_out: int = 500
        self.assertAlmostEqual(servico.preco_da_chamada(Cli(), F()), 0.002)
        self.assertEqual(servico.preco_da_chamada(object(), F()), 0.0)

    def test_mensagem_longa_nao_vira_envio(self):
        servico.pedir(self.db, "x", AGORA)
        cliente = Cliente([{"acao": "usar", "ferramenta": "avisar_mantenedor", "argumentos": json.dumps({"texto": "a" * 501})},
                           {"acao": "responder", "resposta": "não deu"}])
        ex = self._rodar(cliente)
        self.assertEqual(ex.estado, Estado.CONCLUIDA)
        self.assertIn("maior que 500", ex.checkpoint["historico"][0]["observacao"]["erro"])

    def test_link_de_acao_mostra_o_texto_inteiro(self):
        from core.confirmacoes import Confirmacoes
        servico.pedir(self.db, "x", AGORA)
        self._rodar(Cliente([{"acao": "usar", "ferramenta": "avisar_mantenedor",
                              "argumentos": json.dumps({"texto": "texto completo da mensagem"})}]))
        aid = Outbox(self.db).listar()[0].dados["aprovacao_id"]
        codigo = Confirmacoes(self.db).armar(aid, datetime.now(timezone.utc))
        dados = self.client.get(f"/api/confirmacoes/{codigo}").json()
        self.assertIn("texto completo da mensagem", dados["pendente"]["argumentos"])
        self.assertNotIn("texto completo", dados["descricao"])

    def test_busca_indisponivel_vira_observacao(self):
        def quebrada(p):
            raise ConnectionError("x")
        (buscar, _) = servico.ferramentas_padrao(quebrada)
        self.assertIn("indisponível", buscar.executar({"pergunta": "a"})["erro"])
        self.assertIn("pergunta", buscar.executar({})["erro"])

    def test_objetivo_vazio(self):
        with self.assertRaises(ValueError):
            servico.pedir(self.db, "  ", AGORA)

    def test_despachante_entrega_a_mensagem(self):
        from core.despachante import entregador_de_mensagem
        from core.nucleo import banco, outbox
        banco.preparar(self.db)
        c = banco.conectar(self.db)
        with c:
            outbox.enfileirar(c, servico.EFEITO_MENSAGEM, "m1", "no_maximo_uma", {"texto": "olá"}, AGORA)
        c.close()
        enviados = []
        Outbox(self.db).entregar({servico.EFEITO_MENSAGEM: entregador_de_mensagem(enviados.append)}, AGORA)
        self.assertEqual(enviados, ["Do agente: olá"])


if __name__ == "__main__":
    unittest.main()
