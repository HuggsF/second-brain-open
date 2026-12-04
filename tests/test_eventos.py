"""Registro de eventos da demanda: ordem, posição por consumidor e dados sem conteúdo."""
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core.eventos import Eventos


class EventosTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.ev = Eventos(Path(tmp.name) / "demands.db")

    def test_conexao_espera_o_banco_ocupado(self):
        argumentos, conectar = [], sqlite3.connect
        with mock.patch("core.eventos.sqlite3.connect", lambda *a, **k: argumentos.append(k) or conectar(*a, **k)):
            self.ev.registrar("DEM-001", "fase.mudou", "cli")
        self.assertTrue(argumentos)
        self.assertTrue(all(k.get("timeout") == 10 for k in argumentos))

    def test_cada_chamada_fecha_a_conexao(self):
        # o despachante chama pendentes a cada 15 s; conexão que fica aberta esgota os arquivos do processo em ~2h
        abertas, conectar = [], sqlite3.connect
        with mock.patch("core.eventos.sqlite3.connect", lambda *a, **k: abertas.append(conectar(*a, **k)) or abertas[-1]):
            self.ev.confirmar_ate("despachante", self.ev.registrar("DEM-001", "fase.mudou", "cli"))
            self.ev.pendentes("despachante")
        self.assertEqual(len(abertas), 3)
        for c in abertas:
            with self.assertRaises(sqlite3.ProgrammingError):
                c.execute("SELECT 1")

    def test_registrar_e_ler_em_ordem(self):
        a = self.ev.registrar("DEM-001", "artefato.entregue", "cli", {"artefato": "triagem"})
        b = self.ev.registrar("DEM-001", "fase.mudou", "painel:hugo", {"fase_de": "intake", "fase_para": "spike"})
        pendentes = self.ev.pendentes("despachante")
        self.assertEqual([e.id for e in pendentes], [a, b])
        self.assertEqual(pendentes[0].dados, {"artefato": "triagem"})
        self.assertEqual(pendentes[1].quem, "painel:hugo")

    def test_posicao_por_consumidor(self):
        a = self.ev.registrar("DEM-001", "x.y", "cli")
        self.ev.confirmar_ate("despachante", a)
        self.assertEqual(self.ev.pendentes("despachante"), [])
        self.assertEqual(len(self.ev.pendentes("outro")), 1)

    def test_dados_fora_da_lista_sao_recusados(self):
        with self.assertRaises(ValueError):
            self.ev.registrar("DEM-001", "x.y", "cli", {"titulo": "texto da demanda"})

    def test_posicao_nao_volta(self):
        a = self.ev.registrar("DEM-001", "x.y", "cli")
        b = self.ev.registrar("DEM-001", "x.y", "cli")
        self.ev.confirmar_ate("d", b)
        self.ev.confirmar_ate("d", a)
        self.assertEqual(self.ev.pendentes("d"), [])


if __name__ == "__main__":
    unittest.main()
