"""`cli.py orquestrador volta` e `cli.py digest enviar`: leem o ambiente e o perfil, imprimem e batem o pulso."""
import os
import sqlite3
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from click.testing import CliRunner

from cli import cli
from config import settings
from core import pulsos
from core.budget import BudgetConfig
from core.demand_lifecycle import DemandLifecycleService


class OrquestradorCliTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "demands.db"
        self.svc = DemandLifecycleService(self.db)
        self.perfil = SimpleNamespace(budget=BudgetConfig(por_demanda_usd=0.4))
        for troca in (mock.patch.object(settings, "demands_db", self.db),
                      mock.patch("cli._servico_demandas", return_value=(self.svc, frozenset())),
                      mock.patch("core.local_tasks.profile.load_profile", side_effect=lambda: self.perfil),
                      mock.patch("core.local_tasks.answer.default_budget_tracker", return_value=object()),
                      mock.patch("core.agente.servico.disponivel", return_value=2.0)):
            troca.start()
            self.addCleanup(troca.stop)

    def _pulsos(self):
        c = sqlite3.connect(self.db)
        try:
            return {s for (s,) in c.execute("SELECT servico FROM pulsos")}
        finally:
            c.close()

    def test_volta_le_donos_perfil_e_relay(self):
        with mock.patch("core.orquestrador.volta", return_value={"DEM-001": "enviada"}) as volta, \
                mock.patch.dict(os.environ, {"HUGGSOS_DONOS": " Esteira, outro ,"}):
            r = CliRunner().invoke(cli, ["orquestrador", "volta"])
        self.assertEqual(r.exit_code, 0, r.output)
        self.assertIn("DEM-001: enviada", r.output)
        args, kw = volta.call_args
        self.assertEqual(args[2].caminho, "/run/huggsos-openbot/relay.sock")
        self.assertEqual((kw["donos"], kw["disponivel_usd"], kw["estimativa_usd"]), (["Esteira", "outro"], 2.0, 0.4))
        self.assertIn("orquestrador", self._pulsos())

    def test_sem_donos_por_padrao(self):
        with mock.patch("core.orquestrador.volta", return_value={}) as volta, \
                mock.patch.dict(os.environ, {"HUGGSOS_DONOS": ""}):
            r = CliRunner().invoke(cli, ["orquestrador", "volta"])
        self.assertEqual(r.exit_code, 0, r.output)
        self.assertEqual(volta.call_args.kwargs["donos"], [])

    def test_pulso_esperado(self):
        self.assertEqual(pulsos.ESPERADOS["orquestrador"], timedelta(minutes=25))

    def test_digest_uma_vez(self):
        r = CliRunner().invoke(cli, ["digest", "enviar"])
        self.assertEqual(r.exit_code, 0, r.output)
        self.assertIn("digest enfileirado", r.output)
        r = CliRunner().invoke(cli, ["digest", "enviar"])
        self.assertIn("já tinha saído", r.output)


if __name__ == "__main__":
    unittest.main()
