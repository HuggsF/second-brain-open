"""Fichas e banco de demandas fora do repositório (ADR-009): BRAIN_FICHAS_DIR e BRAIN_DEMANDS_DB."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import config
from core.demand_lifecycle import DemandLifecycleService

VARIAVEIS = ("BRAIN_FICHAS_DIR", "BRAIN_DEMANDS_DB")


def _ambiente(**valores):
    limpo = {k: v for k, v in os.environ.items() if k not in VARIAVEIS}
    limpo.update(valores)
    return mock.patch.dict(os.environ, limpo, clear=True)


def _retrato(raiz: Path) -> dict:
    """mtime de cada arquivo de fichas/ e de .runtime/ no repositório."""
    arquivos = {}
    for pasta in (raiz / "fichas", raiz / ".runtime"):
        if pasta.is_dir():
            for p in pasta.rglob("*"):
                if p.is_file():
                    arquivos[p] = p.stat().st_mtime_ns
    return arquivos


class TestConfigFichasEDemandas(unittest.TestCase):
    def test_padroes(self):
        with _ambiente():
            s = config.Settings()
        self.assertEqual(s.fichas_dir, config.BASE_DIR / "fichas")
        self.assertEqual(s.demands_db, config.BASE_DIR / ".runtime" / "demands.db")

    def test_variavel_vazia_vale_o_padrao(self):
        with _ambiente(BRAIN_FICHAS_DIR="", BRAIN_DEMANDS_DB=""):
            s = config.Settings()
        self.assertEqual(s.fichas_dir, config.BASE_DIR / "fichas")
        self.assertEqual(s.demands_db, config.BASE_DIR / ".runtime" / "demands.db")

    def test_relativo_resolve_na_raiz(self):
        with _ambiente(BRAIN_FICHAS_DIR="minhas-fichas", BRAIN_DEMANDS_DB="x/d.db"):
            s = config.Settings()
        self.assertEqual(s.fichas_dir, config.BASE_DIR / "minhas-fichas")
        self.assertEqual(s.demands_db, config.BASE_DIR / "x" / "d.db")

    def test_absoluto_e_respeitado(self):
        alvo = config.BASE_DIR.parent / "fora"
        with _ambiente(BRAIN_FICHAS_DIR=str(alvo), BRAIN_DEMANDS_DB=str(alvo / "d.db")):
            s = config.Settings()
        self.assertEqual(s.fichas_dir, alvo)
        self.assertEqual(s.demands_db, alvo / "d.db")

    def test_servico_sem_caminho_usa_a_configuracao(self):
        with tempfile.TemporaryDirectory() as tmp:
            banco = Path(tmp) / "sub" / "demandas.db"
            with mock.patch.object(config.settings, "demands_db", banco):
                svc = DemandLifecycleService()
            self.assertEqual(svc.db_path, banco)
            self.assertTrue(banco.is_file())


class TestCliForaDoRepositorio(unittest.TestCase):
    """Com as variáveis definidas, o CLI não lê nem grava fichas e demandas dentro do repositório."""

    def _cli(self, ambiente, *args):
        env = {k: v for k, v in os.environ.items() if k not in VARIAVEIS}
        env.update(ambiente)
        env["PYTHONIOENCODING"] = "utf-8"
        return subprocess.run([sys.executable, str(config.BASE_DIR / "cli.py"), *args], env=env,
                              capture_output=True, text=True, encoding="utf-8", timeout=120)

    def test_ficha_e_demanda_ficam_no_diretorio_externo(self):
        with tempfile.TemporaryDirectory() as tmp:
            fichas = Path(tmp) / "fichas"
            (fichas / "_modelos").mkdir(parents=True)
            modelos = config.BASE_DIR / "fichas" / "_modelos"
            for origem in modelos.rglob("*"):
                if origem.is_file():
                    alvo = fichas / "_modelos" / origem.relative_to(modelos)
                    alvo.parent.mkdir(parents=True, exist_ok=True)
                    alvo.write_bytes(origem.read_bytes())
            banco = Path(tmp) / "runtime" / "demands.db"
            ambiente = {"BRAIN_FICHAS_DIR": str(fichas), "BRAIN_DEMANDS_DB": str(banco)}
            antes = _retrato(config.BASE_DIR)

            r = self._cli(ambiente, "ficha", "nova", "projeto-ficticio", "--nome", "Projeto fictício",
                          "--porte", "pequeno")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            r = self._cli(ambiente, "demanda", "nova", "Pedido fictício")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            r = self._cli(ambiente, "ficha", "validar")
            self.assertIn("projeto-ficticio", r.stdout)
            self.assertNotIn("second-brain-open", r.stdout)  # não leu as fichas do repositório

            self.assertTrue((fichas / "projeto-ficticio" / "ficha.md").is_file())
            self.assertTrue(banco.is_file())
            self.assertFalse((config.BASE_DIR / "fichas" / "projeto-ficticio").exists())
            self.assertEqual(_retrato(config.BASE_DIR), antes)


if __name__ == "__main__":
    unittest.main()
