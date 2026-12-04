"""`cli.py descoberta`: `rodar` abre e bate o pulso mesmo sem nada a abrir; `sinais` só lista."""
import sqlite3
import unittest
from datetime import datetime, timedelta, timezone

from core import pulsos
from tests.test_pulsos_cli import Base


class DescobertaCliTests(Base):
    def _falhas(self, n):
        agora = datetime.now(timezone.utc).isoformat(timespec="seconds")
        c = sqlite3.connect(self.db)
        try:
            with c:
                for i in range(n):
                    c.execute("INSERT INTO outbox (efeito, chave, entrega, status, criada, atualizada)"
                              " VALUES ('telegram', ?, 'pelo_menos_uma', 'falhou', ?, ?)", (f"k{i}", agora, agora))
        finally:
            c.close()

    def _descobertas(self):
        c = sqlite3.connect(self.db)
        try:
            return c.execute("SELECT origem, assunto FROM descobertas").fetchall()
        finally:
            c.close()

    def test_rodar_sem_sinal_bate_o_pulso(self):
        r = self._rodar("descoberta", "rodar")
        self.assertEqual(r.exit_code, 0, r.output)
        self.assertIn("descoberta", self._pulsos())

    def test_rodar_imprime_o_id_aberto(self):
        self._falhas(3)
        r = self._rodar("descoberta", "rodar")
        self.assertEqual(r.exit_code, 0, r.output)
        self.assertIn("DEM-", r.output)
        self.assertEqual(self._descobertas(), [("entrega", "telegram")])

    def test_sinais_lista_sem_gravar(self):
        self._falhas(3)
        r = self._rodar("descoberta", "sinais")
        self.assertEqual(r.exit_code, 0, r.output)
        self.assertIn("entrega/telegram", r.output)
        self.assertEqual(self._descobertas(), [])
        self.assertNotIn("descoberta", self._pulsos())

    def test_pulso_esperado(self):
        self.assertEqual(pulsos.ESPERADOS["descoberta"], timedelta(minutes=75))


if __name__ == "__main__":
    unittest.main()
