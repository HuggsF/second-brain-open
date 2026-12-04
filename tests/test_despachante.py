"""Despachante: triagem pendente vira um aviso com link; falha no envio não avança nem duplica."""
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from core.avisos import AvisoFalhou, AvisoIncerto
from core.confirmacoes import Confirmacoes
from core.demand_lifecycle import DemandLifecycleService
from core.despachante import CONSUMIDOR, processar
from core.eventos import Eventos

AGORA = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)
PENDENTE = {"produto": "portal", "t1": False, "t2": False, "t3": False, "t4": False,
            "trilha_sugerida": "operacional", "criterios_de_aceite": ["feito"]}


class DespachanteTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        banco = Path(tmp.name) / "demands.db"
        self.svc = DemandLifecycleService(banco)
        self.ev = Eventos(banco)
        self.cf = Confirmacoes(banco)
        self.d = self.svc.create_demand("Coletor fictício", tags=None)
        self.enviadas, self.botoes = [], []

    def _enviar(self, texto, botao=None):
        self.enviadas.append(texto)
        self.botoes.append(botao)

    def _entregar(self, triagem):
        self.svc.update_artefact(self.d.id, "triagem", triagem)
        return self.ev.registrar(self.d.id, "artefato.entregue", "cli", {"artefato": "triagem"})

    def _processar(self, enviar=None):
        return processar(self.svc, self.ev, self.cf, enviar or self._enviar, "https://os.exemplo", AGORA)

    def _codigo(self, texto):
        return texto.rsplit("/confirmar/", 1)[1]

    def test_triagem_pendente_gera_um_aviso(self):
        self._entregar(PENDENTE)
        self._processar()
        (texto,) = self.enviadas
        self.assertTrue(texto.startswith(f"{self.d.id} · Coletor fictício: triagem pronta, trilha sugerida operacional."))
        tipos = [e.tipo for e in self.ev.pendentes("teste")]
        self.assertEqual(tipos, ["artefato.entregue", "confirmacao.pedida"])
        self._processar()  # o próprio confirmacao.pedida não gera outro aviso
        self.assertEqual(len(self.enviadas), 1)
        self.assertEqual(self.ev.pendentes(CONSUMIDOR), [])

    def test_triagem_ja_aprovada_nao_gera_aviso(self):
        self._entregar({**PENDENTE, "trilha": "operacional", "aprovada_por": "mantenedor"})
        self._processar()
        self.assertEqual(self.enviadas, [])
        self.assertEqual(self.ev.pendentes(CONSUMIDOR), [])

    def test_falha_no_envio_nao_avanca_e_nao_duplica(self):
        self._entregar(PENDENTE)

        def falha(texto, botao=None):
            raise AvisoFalhou("Telegram fora de alcance")
        self._processar(falha)
        self.assertEqual([e.tipo for e in self.ev.pendentes(CONSUMIDOR)], ["confirmacao.pedida"])  # pedido na outbox
        self._processar()
        self.assertEqual(len(self.enviadas), 1)
        self._processar()
        self.assertEqual(len(self.enviadas), 1)
        import sqlite3
        with sqlite3.connect(self.svc.db_path) as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM aprovacoes").fetchone()[0], 1)

    def test_mesma_triagem_gravada_duas_vezes_durante_a_queda_gera_um_aviso(self):
        self._entregar(PENDENTE)
        self._entregar(PENDENTE)
        relatos = []

        def falha(texto, botao=None):
            raise AvisoFalhou("Telegram fora de alcance")
        processar(self.svc, self.ev, self.cf, falha, "https://os.exemplo", AGORA, relatos.append)
        self.assertEqual(len(relatos), 1)
        self.assertIn(self.d.id, relatos[0])
        self._processar()
        self.assertEqual(len(self.enviadas), 1)

    def test_envio_incerto_nao_repete(self):
        self._entregar(PENDENTE)
        relatos = []

        def incerto(texto, botao=None):
            raise AvisoIncerto("sem resposta")
        processar(self.svc, self.ev, self.cf, incerto, "https://os.exemplo", AGORA, relatos.append)
        self.assertEqual(len(relatos), 1)
        self._entregar(PENDENTE)  # a mesma triagem de novo
        self._processar()
        self.assertEqual(self.enviadas, [])
        self.assertEqual(self.ev.pendentes(CONSUMIDOR), [])

    def test_triagem_corrigida_gera_aviso_novo(self):
        self._entregar(PENDENTE)
        self._processar()
        self._entregar({**PENDENTE, "justificativa": "corrigida"})
        self._processar()
        self.assertEqual(len(self.enviadas), 2)

    def test_link_tem_o_codigo_que_abre_a_confirmacao(self):
        evento = self._entregar(PENDENTE)
        self._processar()
        conf = self.cf.abrir(self._codigo(self.enviadas[0]), AGORA)
        self.assertEqual((conf.demanda, conf.tipo, conf.evento_id), (self.d.id, "triagem", evento))
        rotulo, url = self.botoes[0]
        self.assertEqual(url, self.enviadas[0].rsplit("Abrir: ", 1)[1])

    def test_link_de_envio_que_falhou_nao_abre(self):
        self._entregar(PENDENTE)
        textos = []

        def falha(texto, botao=None):
            textos.append(texto)
            raise AvisoFalhou("fora")
        self._processar(falha)
        from core.confirmacoes import CodigoInvalido
        with self.assertRaises(CodigoInvalido):
            self.cf.abrir(self._codigo(textos[0]), AGORA)
        self._processar()
        self.cf.abrir(self._codigo(self.enviadas[0]), AGORA)


if __name__ == "__main__":
    unittest.main()
