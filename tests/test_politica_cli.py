"""`cli.py politica avaliar`: mostra a decisão de cada demanda em intake com triagem e, com --aplicar, aplica."""
import sqlite3
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from click.testing import CliRunner

from cli import cli
from config import settings
from core.budget import BudgetConfig
from core.demand_lifecycle import DemandLifecycleService, Phase
from tests.test_politica import CRITERIO, _triagem


class PoliticaCliTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "demands.db"
        self.svc = DemandLifecycleService(self.db)
        self.perfil = SimpleNamespace(budget=BudgetConfig(por_demanda_usd=0.5))
        self.disponivel = mock.Mock(return_value=1.0)
        for troca in (mock.patch.object(settings, "demands_db", self.db),
                      mock.patch("cli._servico_demandas", return_value=(self.svc, frozenset())),
                      mock.patch("core.local_tasks.profile.load_profile", side_effect=lambda: self.perfil),
                      mock.patch("core.local_tasks.answer.default_budget_tracker", return_value=object()),
                      mock.patch("core.agente.servico.disponivel", self.disponivel)):
            troca.start()
            self.addCleanup(troca.stop)
        self.boa = self._nova(_triagem())
        self.ruim = self._nova(_triagem(trilha="completa"))
        self.svc.create_demand("sem triagem")

    def _nova(self, triagem):
        d = self.svc.create_demand("t")
        self.svc.update_artefact(d.id, "triagem", triagem)
        self.svc.update_artefact(d.id, "criterio_sucesso", CRITERIO)
        return d.id

    def _rodar(self, *args):
        return CliRunner().invoke(cli, ["politica", "avaliar", *args])

    def _decisoes(self):
        c = sqlite3.connect(self.db)
        try:
            return c.execute("SELECT COUNT(*) FROM decisoes_politica").fetchone()[0]
        finally:
            c.close()

    def test_sem_aplicar_so_mostra(self):
        r = self._rodar()
        self.assertEqual(r.exit_code, 0, r.output)
        self.assertIn(f"{self.boa}: aprova", r.output)
        self.assertIn(f"{self.ruim}: vai ao mantenedor", r.output)
        self.assertIn("trilha completa", r.output)
        self.assertEqual(r.output.count("DEM-"), 2)
        self.assertEqual(self.svc.get_demand(self.boa).phase, Phase.INTAKE)
        self.assertEqual(self._decisoes(), 0)
        self.assertIn(self.boa, [c.kwargs.get("demanda") for c in self.disponivel.call_args_list])

    def test_aplicar_move_a_aprovada(self):
        r = self._rodar("--aplicar")
        self.assertEqual(r.exit_code, 0, r.output)
        self.assertEqual(self.svc.get_demand(self.boa).phase, Phase.SPIKE)
        self.assertEqual(self.svc.get_demand(self.ruim).phase, Phase.INTAKE)
        self.assertEqual(self._decisoes(), 2)

    def test_uma_demanda(self):
        r = self._rodar("--demanda", self.ruim.lower())
        self.assertEqual(r.exit_code, 0, r.output)
        self.assertNotIn(self.boa, r.output)
        self.assertIn(self.ruim, r.output)

    def test_estimativa_acima_do_disponivel_recusa(self):
        self.disponivel.return_value = 0.4
        r = self._rodar("--demanda", self.boa)
        self.assertIn("vai ao mantenedor", r.output)
        self.assertIn("estimativa US$ 0.50", r.output)

    def test_sem_orcamento_no_perfil_nada_passa(self):
        self.perfil = SimpleNamespace(budget=None)
        r = self._rodar("--demanda", self.boa, "--aplicar")
        self.assertEqual(r.exit_code, 0, r.output)
        self.assertIn("vai ao mantenedor", r.output)
        self.assertEqual(self.svc.get_demand(self.boa).phase, Phase.INTAKE)


if __name__ == "__main__":
    unittest.main()
