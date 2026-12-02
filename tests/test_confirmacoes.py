"""Confirmação de uso único: o código vale uma vez, vence em 48 h e só o hash fica no banco."""
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from core.confirmacoes import CodigoInvalido, CodigoVencido, Confirmacoes, VALIDADE

AGORA = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)


class ConfirmacoesTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.banco = Path(tmp.name) / "demands.db"
        self.cf = Confirmacoes(self.banco)
        self.codigo = self.cf.pedir("DEM-001", "triagem", 7, "versao-a", AGORA)

    def test_pedir_e_abrir(self):
        c = self.cf.abrir(self.codigo, AGORA + timedelta(hours=1))
        self.assertEqual((c.demanda, c.tipo, c.evento_id, c.versao), ("DEM-001", "triagem", 7, "versao-a"))
        self.assertIsNone(c.resposta)
        self.assertEqual(VALIDADE, timedelta(hours=48))

    def test_codigo_guardado_so_como_hash(self):
        with sqlite3.connect(self.banco) as c:
            linhas = c.execute("SELECT * FROM confirmacoes").fetchall()
        self.assertTrue(linhas)
        self.assertNotIn(self.codigo, repr(linhas))

    def test_segunda_resposta_e_recusada(self):
        c = self.cf.responder(self.codigo, "aprovada", "", AGORA)
        self.assertEqual(c.resposta, "aprovada")
        with self.assertRaises(CodigoVencido):
            self.cf.responder(self.codigo, "aprovada", "", AGORA)
        with self.assertRaises(CodigoVencido):
            self.cf.abrir(self.codigo, AGORA)

    def test_expirado_e_recusado(self):
        depois = AGORA + VALIDADE + timedelta(seconds=1)
        with self.assertRaises(CodigoVencido):
            self.cf.abrir(self.codigo, depois)
        with self.assertRaises(CodigoVencido):
            self.cf.responder(self.codigo, "aprovada", "", depois)

    def test_codigo_malformado_e_invalido(self):
        for ruim in ("", "../x", "a" * 500, "x" * 30 + "!"):
            with self.assertRaises(CodigoInvalido):
                self.cf.abrir(ruim, AGORA)
        with self.assertRaises(CodigoInvalido):
            self.cf.abrir("A" * 43, AGORA)  # bem formado, mas nunca emitido

    def test_devolver_exige_motivo(self):
        with self.assertRaises(ValueError):
            self.cf.responder(self.codigo, "devolvida", "  ", AGORA)
        with self.assertRaises(ValueError):
            self.cf.responder(self.codigo, "talvez", "", AGORA)
        c = self.cf.responder(self.codigo, "devolvida", "falta o critério", AGORA)
        self.assertEqual((c.resposta, c.motivo), ("devolvida", "falta o critério"))


if __name__ == "__main__":
    unittest.main()
