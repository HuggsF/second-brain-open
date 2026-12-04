"""Tabelas das sessões do Claude Code no esquema do núcleo."""
import sqlite3

import pytest

from core.nucleo import banco


def _esquema(db):
    with sqlite3.connect(db) as c:
        return sorted(c.execute("SELECT type, name, sql FROM sqlite_master WHERE name LIKE '%sessao%'"
                                " OR name LIKE '%sessoes%' ORDER BY name").fetchall())


def test_preparar_cria_tabelas_de_sessao(tmp_path):
    db = tmp_path / "demands.db"
    banco.preparar(db)
    with sqlite3.connect(db) as c:
        tabelas = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        indices = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='index'")}
        colunas_sessoes = {r[1] for r in c.execute("PRAGMA table_info(sessoes_claude)")}
        colunas_eventos = {r[1] for r in c.execute("PRAGMA table_info(eventos_sessao)")}
    assert {"sessoes_claude", "eventos_sessao"} <= tabelas
    assert colunas_sessoes == {"id", "projeto", "worktree", "branch", "estado", "mensagens", "criada",
                               "atualizada", "processo", "motivo"}
    assert colunas_eventos == {"id", "sessao", "tipo", "quando", "dados"}
    assert "eventos_sessao_sessao" in indices


def test_preparar_duas_vezes_nao_muda(tmp_path):
    db = tmp_path / "demands.db"
    banco.preparar(db)
    antes = _esquema(db)
    banco.preparar(db)
    assert _esquema(db) == antes


def test_estado_invalido_recusado(tmp_path):
    db = tmp_path / "demands.db"
    banco.preparar(db)
    with sqlite3.connect(db) as c:
        with pytest.raises(sqlite3.IntegrityError):
            c.execute("INSERT INTO sessoes_claude (id, projeto, worktree, branch, estado, criada, atualizada)"
                      " VALUES ('s1', 'p', 'w', 'b', 'rodando', 'c', 'c')")
