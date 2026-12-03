"""Descoberta: sinais que o sistema já mede viram demandas em intake, com evidência e critério; nada anda sozinho."""
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from core import descoberta, pausa, politica
from core.demand_lifecycle import DemandLifecycleService, Phase

AGORA = datetime(2026, 12, 3, 15, 0, tzinfo=timezone.utc)


def _iso(t):
    return t.isoformat(timespec="seconds")


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "demands.db"
        self.svc = DemandLifecycleService(self.db)

    def _sql(self, sql, *args):
        c = sqlite3.connect(self.db)
        try:
            with c:
                return c.execute(sql, args).fetchall()
        finally:
            c.close()

    def _outbox(self, efeito, n, quando=AGORA, status="falhou"):
        for i in range(n):
            self._sql("INSERT INTO outbox (efeito, chave, entrega, status, criada, atualizada)"
                      " VALUES (?, ?, 'pelo_menos_uma', ?, ?, ?)",
                      efeito, f"{efeito}-{status}-{quando}-{i}", status, _iso(quando), _iso(quando))

    def _execucoes(self, tipo, n, quando=AGORA):
        for _ in range(n):
            self._sql("INSERT INTO execucoes (tipo, estado, criada, atualizada) VALUES (?, 'falhou', ?, ?)",
                      tipo, _iso(quando), _iso(quando))

    def _parada(self, fase, dias):
        d = self.svc.create_demand("parada", "")
        self._sql("UPDATE demands SET phase = ?, updated_at = ? WHERE id = ?",
                  fase, _iso(AGORA - timedelta(days=dias)), d.id)
        return d.id

    def _travas(self, dia, bloqueios):
        self._sql("INSERT INTO travas (dia, servico, bloqueios) VALUES (?, 'agente', ?)", dia, bloqueios)


class FontesTests(Base):
    def test_falhas_de_entrega_gera_com_3(self):
        self._outbox("telegram", 3)
        self._outbox("telegram", 5, status="entregue")
        self._outbox("email", 3, quando=AGORA - timedelta(days=8))
        sinais = descoberta.falhas_de_entrega(self.db, AGORA)
        self.assertEqual([(s.origem, s.assunto) for s in sinais], [("entrega", "telegram")])
        self.assertEqual(sinais[0].criterio_sucesso,
                         {"metrica": "falhas de telegram em 7 dias", "linha_base": "3", "alvo": "0"})
        self.assertIn("3", sinais[0].evidencia)

    def test_falhas_de_entrega_abaixo_do_limiar(self):
        self._outbox("telegram", 2)
        self.assertEqual(descoberta.falhas_de_entrega(self.db, AGORA), [])

    def test_falhas_de_passos_gera_com_3(self):
        self._execucoes("agente", 4)
        sinais = descoberta.falhas_de_passos(self.db, AGORA)
        self.assertEqual([(s.origem, s.assunto) for s in sinais], [("passos", "agente")])
        self.assertEqual(sinais[0].criterio_sucesso["linha_base"], "4")

    def test_falhas_de_passos_abaixo_do_limiar(self):
        self._execucoes("agente", 2)
        self._execucoes("agente", 3, quando=AGORA - timedelta(days=10))
        self.assertEqual(descoberta.falhas_de_passos(self.db, AGORA), [])

    def test_demandas_paradas_gera_acima_de_7_dias(self):
        dem = self._parada("dev", 9)
        self._parada("intake", 30)  # intake não conta: é o mantenedor que ainda não triou
        sinais = descoberta.demandas_paradas(self.db, AGORA)
        self.assertEqual([(s.origem, s.assunto) for s in sinais], [("parada", dem)])
        self.assertEqual(sinais[0].criterio_sucesso["linha_base"], "9")
        self.assertEqual(sinais[0].criterio_sucesso["alvo"], "0")

    def test_demandas_paradas_abaixo_do_limiar(self):
        self._parada("review", 6)
        self.assertEqual(descoberta.demandas_paradas(self.db, AGORA), [])

    def test_gatilho_banco_dispara_com_mais_de_5_num_dia(self):
        self._travas("2026-12-01", 4)
        self._sql("INSERT INTO travas (dia, servico, bloqueios) VALUES ('2026-12-01', 'ponte', 2)")
        sinais = descoberta.gatilho_banco(self.db, AGORA)
        self.assertEqual([(s.origem, s.assunto) for s in sinais], [("banco", "postgresql")])
        self.assertIn("T3", sinais[0].descricao)
        self.assertIn("ADR", sinais[0].descricao)
        self.assertEqual(sinais[0].criterio_sucesso["linha_base"], "6")

    def test_gatilho_banco_abaixo_do_limiar(self):
        self._travas("2026-12-02", 5)
        self._travas("2026-11-20", 50)  # fora dos 7 dias
        self.assertEqual(descoberta.gatilho_banco(self.db, AGORA), [])

    def test_fonte_nao_grava(self):
        self._outbox("telegram", 3)
        descoberta.falhas_de_entrega(self.db, AGORA)
        self.assertEqual(self._sql("SELECT COUNT(*) FROM descobertas"), [(0,)])


class RodarTests(Base):
    def _rodar(self, agora=AGORA):
        return descoberta.rodar(self.svc, self.db, agora)

    def test_abre_com_artefatos_e_linha(self):
        self._outbox("telegram", 3)
        [dem] = self._rodar()
        d = self.svc.get_demand(dem)
        self.assertEqual(d.source, "descoberta")
        self.assertEqual(d.phase, Phase.INTAKE)
        self.assertEqual(d.artefacts["criterio_sucesso"]["linha_base"], "3")
        self.assertIn("3", d.artefacts["evidencia"])
        self.assertEqual(self._sql("SELECT origem, assunto, demanda FROM descobertas"), [("entrega", "telegram", dem)])
        self.assertEqual(self._sql("SELECT dados FROM eventos WHERE tipo = 'descoberta.abriu'"),
                         [('{"origem": "entrega"}',)])

    def test_intake_sem_triagem_e_a_politica_nao_aprova(self):
        self._outbox("telegram", 3)
        [dem] = self._rodar()
        d = self.svc.get_demand(dem)
        self.assertNotIn("triagem", d.artefacts)
        self.assertFalse(politica.avaliar(d, em_andamento=0, disponivel_usd=10, estimativa_usd=0,
                                          pausado=False).aprova)

    def test_nao_reabre_chave_aberta(self):
        self._outbox("telegram", 3)
        self._rodar()
        self._outbox("telegram", 3, quando=AGORA + timedelta(days=40))
        self.assertEqual(self._rodar(AGORA + timedelta(days=40)), [])

    def test_nao_reabre_recusada_ha_menos_de_30_dias(self):
        self._outbox("telegram", 3)
        [dem] = self._rodar()
        self.svc.cancel_demand(dem, "não é problema")
        self._outbox("telegram", 3, quando=AGORA + timedelta(days=29))
        self.assertEqual(self._rodar(AGORA + timedelta(days=29)), [])

    def test_nao_reabre_resolvida_ha_pouco(self):
        self._outbox("telegram", 3)
        [dem] = self._rodar()
        self._sql("UPDATE demands SET phase = 'done' WHERE id = ?", dem)
        self.assertEqual(self._rodar(AGORA + timedelta(days=5)), [])

    def test_reabre_depois_de_30_dias(self):
        self._outbox("telegram", 3)
        [dem] = self._rodar()
        self.svc.cancel_demand(dem, "não é problema")
        depois = AGORA + timedelta(days=31)
        self._outbox("telegram", 3, quando=depois)
        [nova] = self._rodar(depois)
        self.assertNotEqual(nova, dem)
        self.assertEqual(self._sql("SELECT demanda FROM descobertas"), [(nova,)])

    def test_maximo_de_3_por_dia(self):
        for efeito in ("a", "b", "c", "d"):
            self._outbox(efeito, 3)
        self.assertEqual(len(self._rodar()), 3)
        self.assertEqual(self._rodar(AGORA + timedelta(hours=1)), [])
        self.assertEqual(len(self._rodar(AGORA + timedelta(days=1))), 1)

    def test_pausado_nao_abre(self):
        self._outbox("telegram", 3)
        pausa.pausar(self.db, "telegram", AGORA)
        with mock.patch.object(descoberta, "falhas_de_entrega") as fonte:
            self.assertEqual(self._rodar(), [])
        fonte.assert_not_called()

    def test_fonte_que_quebra_nao_impede_as_outras(self):
        self._outbox("telegram", 3)
        with mock.patch.object(descoberta, "gatilho_banco", side_effect=RuntimeError("quebrou")):
            self.assertEqual(len(self._rodar()), 1)


if __name__ == "__main__":
    unittest.main()
