"""Os laços do cli batem o pulso a cada volta (inclusive quando a volta falha) e contam o banco travado."""
import os
import sqlite3
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from click.testing import CliRunner

from cli import cli
from config import settings
from core import pulsos
from core.nucleo import banco

TRAVADO = sqlite3.OperationalError("database is locked")


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "demands.db"
        banco.preparar(self.db)
        for troca in (mock.patch.object(settings, "demands_db", self.db),
                      mock.patch.dict(os.environ, {"HUGGSOS_TELEGRAM_CHAT": "", "HUGGSOS_REPOS": ""})):
            troca.start()
            self.addCleanup(troca.stop)

    def _rodar(self, *args):
        return CliRunner().invoke(cli, list(args))

    def _pulsos(self):
        c = sqlite3.connect(self.db)
        try:
            return {s for (s,) in c.execute("SELECT servico FROM pulsos")}
        finally:
            c.close()


class LacosTests(Base):
    def test_ponte_bate_e_conta_o_banco_travado(self):
        with mock.patch("core.ponte.processar", side_effect=TRAVADO):
            r = self._rodar("ponte", "--uma-vez")
        self.assertEqual(r.exit_code, 0, r.output)
        self.assertEqual(self._pulsos(), {"ponte"})
        self.assertEqual(pulsos.resumo_travas(self.db, datetime.now(timezone.utc)), (1, 0))

    def test_despachante_bate_e_conta_o_banco_travado(self):
        with mock.patch("cli._servico_demandas", return_value=(None, {})), \
                mock.patch("core.despachante.processar", side_effect=TRAVADO), \
                mock.patch.dict(os.environ, {"HUGGSOS_LINK_BASE": "https://painel.exemplo"}):
            r = self._rodar("despachante", "--uma-vez")
        self.assertEqual(r.exit_code, 0, r.output)
        self.assertEqual(self._pulsos(), {"despachante"})
        self.assertEqual(pulsos.resumo_travas(self.db, datetime.now(timezone.utc)), (1, 0))

    def test_agente_bate_e_conta_o_banco_travado(self):
        perfil = mock.Mock(providers=[])
        with mock.patch("core.local_tasks.profile.load_profile", return_value=perfil), \
                mock.patch("core.local_tasks.providers.build_client"), \
                mock.patch("core.local_tasks.answer.default_budget_tracker"), \
                mock.patch("core.agente.servico.esquema_do_perfil", return_value={}), \
                mock.patch("core.agente.servico.rodar_uma", side_effect=TRAVADO):
            r = self._rodar("agente", "rodar", "--uma-vez")
        self.assertEqual(r.exit_code, 0, r.output)
        self.assertEqual(self._pulsos(), {"agente"})
        self.assertEqual(pulsos.resumo_travas(self.db, datetime.now(timezone.utc)), (1, 0))

    def test_outro_erro_do_banco_nao_conta_como_trava(self):
        with mock.patch("cli._servico_demandas", return_value=(None, {})), \
                mock.patch("core.despachante.processar", side_effect=sqlite3.OperationalError("no such table: x")), \
                mock.patch.dict(os.environ, {"HUGGSOS_LINK_BASE": "https://painel.exemplo"}):
            self._rodar("despachante", "--uma-vez")
        self.assertEqual(pulsos.resumo_travas(self.db, datetime.now(timezone.utc)), (0, 0))

    def test_coletor_bate_no_fim(self):
        r = self._rodar("coletor", "rodar", "--sem-telegram")
        self.assertEqual(r.exit_code, 0, r.output)
        self.assertEqual(self._pulsos(), {"coletor"})


if __name__ == "__main__":
    unittest.main()
