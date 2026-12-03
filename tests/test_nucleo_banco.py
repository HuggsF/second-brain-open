"""Esquema do núcleo: cria as tabelas e migra o banco da fatia 1 sem perder linha."""
import sqlite3
import tempfile
import unittest
from pathlib import Path

from core.nucleo import banco

TABELAS = {"eventos", "posicoes", "execucoes", "transicoes", "aprovacoes", "outbox", "reservas"}


class BancoTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "demands.db"

    def _tabelas(self):
        with sqlite3.connect(self.db) as c:
            return {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}

    def test_banco_novo_tem_todas_as_tabelas_e_repreparar_nao_muda(self):
        banco.preparar(self.db)
        banco.preparar(self.db)
        self.assertTrue(TABELAS <= self._tabelas())
        self.assertNotIn("confirmacoes", self._tabelas())

    def test_migra_o_banco_da_fatia_1(self):
        with sqlite3.connect(self.db) as c:
            c.execute("CREATE TABLE eventos (id INTEGER PRIMARY KEY AUTOINCREMENT, demanda TEXT NOT NULL,"
                      " tipo TEXT NOT NULL, quando TEXT NOT NULL, quem TEXT NOT NULL, dados TEXT NOT NULL DEFAULT '{}')")
            c.execute("CREATE TABLE posicoes (consumidor TEXT PRIMARY KEY, evento_id INTEGER NOT NULL)")
            c.execute("CREATE TABLE confirmacoes (codigo_hash TEXT PRIMARY KEY, demanda TEXT NOT NULL,"
                      " tipo TEXT NOT NULL, evento_id INTEGER NOT NULL, versao TEXT NOT NULL, criada TEXT NOT NULL,"
                      " expira TEXT NOT NULL, respondida_em TEXT, resposta TEXT, motivo TEXT NOT NULL DEFAULT '')")
            c.execute("INSERT INTO eventos (demanda, tipo, quando, quem, dados) VALUES"
                      " ('DEM-1', 'artefato.entregue', '2026-12-03T01:00:00+00:00', 'cli', '{\"artefato\": \"triagem\"}')")
            c.execute("INSERT INTO posicoes VALUES ('despachante', 1)")
            c.execute("INSERT INTO confirmacoes VALUES ('h1', 'DEM-1', 'triagem', 1, 'v1', 'c', 'e', 'r', 'aprovada', '')")
        banco.preparar(self.db)
        self.assertNotIn("confirmacoes", self._tabelas())
        with sqlite3.connect(self.db) as c:
            ev = c.execute("SELECT demanda, tipo, fonte, id_externo FROM eventos").fetchall()
            ap = c.execute("SELECT codigo_hash, demanda, tipo, evento_id, versao, resposta FROM aprovacoes").fetchall()
            pos = c.execute("SELECT * FROM posicoes").fetchall()
        self.assertEqual(ev, [("DEM-1", "artefato.entregue", "huggsos", None)])
        self.assertEqual(ap, [("h1", "DEM-1", "triagem", 1, "v1", "aprovada")])
        self.assertEqual(pos, [("despachante", 1)])

    def test_evento_externo_e_unico_por_fonte(self):
        banco.preparar(self.db)
        with sqlite3.connect(self.db) as c:
            ins = ("INSERT INTO eventos (demanda, tipo, quando, quem, fonte, id_externo) "
                   "VALUES ('', 'msg', 'q', 'coletor', ?, ?)")
            c.execute(ins, ("email", "m1"))
            c.execute(ins, ("git", "m1"))
            c.execute(ins, ("email", None))
            c.execute(ins, ("email", None))
            with self.assertRaises(sqlite3.IntegrityError):
                c.execute(ins, ("email", "m1"))


if __name__ == "__main__":
    unittest.main()
