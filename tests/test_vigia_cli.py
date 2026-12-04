"""`cli.py vigia`: avisa direto pelo Telegram quem parou de bater, uma vez, mesmo com o sistema pausado."""
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

from core import pulsos
from core.avisos import AvisoFalhou
from tests.test_pulsos_cli import Base


class VigiaTests(Base):
    def setUp(self):
        super().setUp()
        self.enviadas = []
        troca = mock.patch("core.avisos.enviar", side_effect=self.enviadas.append)
        troca.start()
        self.addCleanup(troca.stop)
        pulsos.bater(self.db, "despachante", datetime.now(timezone.utc) - timedelta(minutes=10))

    def test_avisa_e_bate_o_proprio_pulso(self):
        r = self._rodar("vigia")
        self.assertEqual(r.exit_code, 0, r.output)
        self.assertEqual(len(self.enviadas), 1)
        self.assertIn("despachante sem sinal desde", self.enviadas[0])
        self.assertIn("vigia", self._pulsos())
        self._rodar("vigia")
        self.assertEqual(len(self.enviadas), 1)

    def test_avisa_mesmo_pausado(self):
        from core import pausa
        pausa.pausar(self.db, "telegram", datetime.now(timezone.utc))
        self._rodar("vigia")
        self.assertEqual(len(self.enviadas), 1)

    def test_telegram_fora_sai_1_e_tenta_na_proxima(self):
        with mock.patch("core.avisos.enviar", side_effect=AvisoFalhou("fora")):
            r = self._rodar("vigia")
        self.assertEqual(r.exit_code, 1, r.output)
        self._rodar("vigia")
        self.assertEqual(len(self.enviadas), 1)

    def test_estado_mostra_e_nao_envia(self):
        pulsos.registrar_trava(self.db, "nucleo", datetime.now(timezone.utc), lenta=True)
        r = self._rodar("vigia", "--estado")
        self.assertEqual(r.exit_code, 0, r.output)
        self.assertEqual(self.enviadas, [])
        self.assertIn("despachante: último pulso", r.output)
        self.assertIn("atrasado", r.output)
        self.assertIn("ponte: sem pulso", r.output)
        self.assertIn("Travas do banco hoje: 0 bloqueios, 1 esperas lentas.", r.output)


if __name__ == "__main__":
    unittest.main()
