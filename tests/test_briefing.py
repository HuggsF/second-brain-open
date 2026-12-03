"""Briefing diário e relatório semanal: itens dos dados, no máximo 5, uma vez por dia, avaliação e concordância."""
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from starlette.testclient import TestClient

from config import settings
from core import briefing
from core.confirmacoes import CodigoVencido, Confirmacoes
from core.demand_lifecycle import DemandLifecycleService
from core.despachante import entregador_de_briefing, entregador_de_texto
from core.nucleo import banco
from core.nucleo.execucoes import Estado, Execucoes
from core.nucleo.outbox import Outbox

AGORA = datetime(2026, 12, 3, 10, 30, tzinfo=timezone.utc)  # 7h30 em Brasília


class BriefingTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.db = self.base / "demands.db"
        troca = mock.patch.object(settings, "demands_db", self.db)
        troca.start()
        self.addCleanup(troca.stop)
        self.svc = DemandLifecycleService(self.db)
        banco.preparar(self.db)

    def _pedido(self, descricao="Publicar algo", horas=3):
        c = banco.conectar(self.db)
        with c:
            aid = Confirmacoes.pedir_acao(c, descricao, AGORA - timedelta(hours=horas))
        c.close()
        return aid

    def test_itens_vem_dos_dados_em_ordem_de_urgencia(self):
        self._pedido("Enviar e-mail a fulano@x.com", horas=5)
        exs = Execucoes(self.db)
        eid = exs.criar("react", AGORA - timedelta(hours=1))
        exs.mudar(eid, Estado.FALHOU, "x", AGORA - timedelta(hours=1), motivo="passo pensar:0: ValueError")
        d = self.svc.create_demand("Backup do vault", tags=None)
        self.svc.create_demand("Recente", tags=None)
        import sqlite3
        with sqlite3.connect(self.db) as c:  # parada há 10 dias
            c.execute("UPDATE demands SET updated_at = ? WHERE id = ?", ((AGORA - timedelta(days=10)).isoformat(), d.id))
        itens = briefing.itens(self.db, self.svc, AGORA)
        self.assertEqual([i.chave.split(":")[0] for i in itens], ["aprovacao", "execucao-falhou", "parada"])
        self.assertIn("há 5h", itens[0].texto)
        self.assertNotIn("fulano", itens[0].texto)  # a descrição fica atrás do link
        self.assertNotIn("ValueError", itens[1].texto)
        self.assertIn("em intake há 10 dias", itens[2].texto)

    def test_no_maximo_cinco_e_uma_vez_por_dia(self):
        for n in range(7):
            self._pedido(f"pedido {n}")
        aid = briefing.enfileirar_briefing(self.db, self.svc, AGORA)
        self.assertIsNotNone(aid)
        self.assertIsNone(briefing.enfileirar_briefing(self.db, self.svc, AGORA + timedelta(hours=2)))
        (it,) = [i for i in Outbox(self.db).listar() if i.efeito == briefing.EFEITO_BRIEFING]
        self.assertEqual(it.dados["itens"], 5)
        self.assertEqual(it.dados["texto"].count("\n"), 5)
        self.assertTrue(it.dados["texto"].startswith("Bom dia. Briefing de 03/12, 5 itens:"))
        self.assertIsNotNone(briefing.enfileirar_briefing(self.db, self.svc, AGORA + timedelta(days=1)))

    def test_dia_vazio(self):
        briefing.enfileirar_briefing(self.db, self.svc, AGORA)
        (it,) = Outbox(self.db).listar()
        self.assertEqual(it.dados["texto"], "Bom dia. Briefing de 03/12: nada pedindo você hoje.")
        enviados = []
        Outbox(self.db).entregar({briefing.EFEITO_BRIEFING: entregador_de_briefing(
            Confirmacoes(self.db), lambda t, botao=None: enviados.append((t, botao)), "https://os.exemplo", AGORA)}, AGORA)
        self.assertEqual(enviados, [("Bom dia. Briefing de 03/12: nada pedindo você hoje.", None)])

    def _entregar(self):
        enviados = []
        Outbox(self.db).entregar({briefing.EFEITO_BRIEFING: entregador_de_briefing(
            Confirmacoes(self.db), lambda t, botao=None: enviados.append((t, botao)), "https://os.exemplo", AGORA)}, AGORA)
        return enviados

    def test_avaliacao_pelo_link_e_concordancia(self):
        from backend import painel_api
        self._pedido("a")
        self._pedido("b")
        briefing.enfileirar_briefing(self.db, self.svc, AGORA)
        ((texto, (rotulo, link)),) = self._entregar()
        self.assertIn("Avaliar: https://os.exemplo/confirmar/", texto)
        codigo = link.rsplit("/", 1)[1]
        cliente = TestClient(painel_api.criar_app(web_dir=self.base / "web"))
        dados = cliente.get(f"/api/confirmacoes/{codigo}").json()
        self.assertEqual(dados["tipo"], "briefing")
        self.assertEqual([i["ordem"] for i in dados["itens"]], [0, 1])
        self.assertEqual(cliente.post(f"/api/confirmacoes/{codigo}", json={"notas": {"0": True}}).status_code, 400)
        self.assertEqual(cliente.post(f"/api/confirmacoes/{codigo}", json={"notas": {"0": True, "7": False}}).status_code, 400)
        r = cliente.post(f"/api/confirmacoes/{codigo}", json={"notas": {"0": True, "1": False}})
        self.assertEqual(r.json(), {"resposta": "avaliada", "avaliados": 2})
        self.assertEqual(cliente.post(f"/api/confirmacoes/{codigo}", json={"notas": {"0": True, "1": True}}).status_code, 410)
        self.assertEqual(briefing.concordancia(self.db, AGORA), (1, 2, 2))
        self.assertEqual(briefing.concordancia(self.db, AGORA + timedelta(days=31)), (0, 0, 0))
        briefing.enfileirar_briefing(self.db, self.svc, AGORA + timedelta(days=1))  # outro, sem avaliação
        self.assertEqual(briefing.concordancia(self.db, AGORA + timedelta(days=1)), (1, 2, 4))

    def test_avaliacao_recusada_nao_grava_parte(self):
        self._pedido("a")
        briefing.enfileirar_briefing(self.db, self.svc, AGORA)
        codigo = self._entregar()[0][1][1].rsplit("/", 1)[1]
        with self.assertRaises(ValueError):
            briefing.avaliar(self.db, codigo, {"0": "sim"}, AGORA)
        Confirmacoes(self.db).abrir(codigo, AGORA)  # o link segue aberto
        self.assertEqual(briefing.concordancia(self.db, AGORA), (0, 0, 1))

    def test_ordem_repetida_nao_completa_a_avaliacao(self):
        self._pedido("a")
        self._pedido("b")
        briefing.enfileirar_briefing(self.db, self.svc, AGORA)
        codigo = self._entregar()[0][1][1].rsplit("/", 1)[1]
        with self.assertRaises(ValueError):
            briefing.avaliar(self.db, codigo, {"0": True, "00": False}, AGORA)

    def test_link_vencido_manda_o_briefing_sem_link(self):
        self._pedido("a")
        briefing.enfileirar_briefing(self.db, self.svc, AGORA)
        enviados = []
        Outbox(self.db).entregar({briefing.EFEITO_BRIEFING: entregador_de_briefing(
            Confirmacoes(self.db), lambda t, botao=None: enviados.append((t, botao)), "https://os.exemplo",
            AGORA + timedelta(days=3))}, AGORA + timedelta(days=3))
        ((texto, botao),) = enviados
        self.assertIsNone(botao)
        self.assertNotIn("Avaliar", texto)

    def test_relatorio_atrasado_para_segunda_conta_como_da_semana(self):
        segunda = datetime(2026, 12, 7, 13, 0, tzinfo=timezone.utc)  # o domingo 20h se perdeu
        self.assertTrue(briefing.enfileirar_relatorio(self.db, segunda))
        self.assertTrue(briefing.enfileirar_relatorio(self.db, datetime(2026, 12, 13, 23, 0, tzinfo=timezone.utc)))

    def test_aviso_que_nao_saiu_mata_o_link(self):
        from core.avisos import AvisoFalhou
        self._pedido("a")
        briefing.enfileirar_briefing(self.db, self.svc, AGORA)
        links = []

        def falha(t, botao=None):
            links.append(botao[1])
            raise AvisoFalhou("fora")
        Outbox(self.db).entregar({briefing.EFEITO_BRIEFING: entregador_de_briefing(
            Confirmacoes(self.db), falha, "https://os.exemplo", AGORA)}, AGORA)
        from core.confirmacoes import CodigoInvalido
        with self.assertRaises(CodigoInvalido):
            Confirmacoes(self.db).abrir(links[0].rsplit("/", 1)[1], AGORA)
        self.assertEqual(len(self._entregar()), 1)  # a próxima volta manda com link novo

    def test_relatorio_semanal_uma_vez_por_semana(self):
        d = self.svc.create_demand("Coletor", tags=None)
        from core.eventos import Eventos
        Eventos(self.db).registrar(d.id, "fase.mudou", "painel", {"fase_de": "intake", "fase_para": "spike"},
                                   AGORA - timedelta(days=2))
        aid = self._pedido("x")
        codigo = Confirmacoes(self.db).armar(aid, AGORA)
        Confirmacoes(self.db).responder(codigo, "aprovada", "", AGORA)
        domingo = datetime(2026, 12, 6, 23, 0, tzinfo=timezone.utc)
        self.assertTrue(briefing.enfileirar_relatorio(self.db, domingo))
        self.assertFalse(briefing.enfileirar_relatorio(self.db, domingo + timedelta(minutes=5)))
        (it,) = Outbox(self.db).listar()
        texto = it.dados["texto"]
        self.assertTrue(texto.startswith("Relatório da semana, 29/11 a 06/12."))
        self.assertIn(f"Demandas que mudaram de fase: 1: {d.id} (intake → spike).", texto)
        self.assertIn("Pedidos de ok respondidos: 1 (mediana 3h).", texto)
        enviados = []
        Outbox(self.db).entregar({briefing.EFEITO_TEXTO: entregador_de_texto(enviados.append)}, domingo)
        self.assertEqual(enviados, [texto])


if __name__ == "__main__":
    unittest.main()
