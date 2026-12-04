"""Esquema do núcleo no banco das demandas (SQLite WAL) e a migração da fatia 1.

A fatia 1 tinha `eventos` sem fonte e `confirmacoes`. A Fase 4 junta as duas às tabelas novas: `eventos` ganha
fonte, id externo e hash; `confirmacoes` vira `aprovacoes` por cópia, na mesma transação, sem perder linha.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

_TABELAS = (
    "CREATE TABLE IF NOT EXISTS eventos (id INTEGER PRIMARY KEY AUTOINCREMENT, demanda TEXT NOT NULL,"
    " tipo TEXT NOT NULL, quando TEXT NOT NULL, quem TEXT NOT NULL, dados TEXT NOT NULL DEFAULT '{}',"
    " fonte TEXT NOT NULL DEFAULT 'huggsos', id_externo TEXT, hash TEXT NOT NULL DEFAULT '')",
    "CREATE TABLE IF NOT EXISTS posicoes (consumidor TEXT PRIMARY KEY, evento_id INTEGER NOT NULL)",
    "CREATE TABLE IF NOT EXISTS aprovacoes (id INTEGER PRIMARY KEY AUTOINCREMENT, codigo_hash TEXT UNIQUE,"
    " demanda TEXT NOT NULL DEFAULT '', tipo TEXT NOT NULL, execucao_id INTEGER, evento_id INTEGER,"
    " versao TEXT NOT NULL DEFAULT '', efeito TEXT NOT NULL DEFAULT '', custo_reservado REAL NOT NULL DEFAULT 0,"
    " criada TEXT NOT NULL, expira TEXT NOT NULL, respondida_em TEXT, resposta TEXT,"
    " motivo TEXT NOT NULL DEFAULT '', quem TEXT NOT NULL DEFAULT '', descricao TEXT NOT NULL DEFAULT '')",
    "CREATE TABLE IF NOT EXISTS execucoes (id INTEGER PRIMARY KEY AUTOINCREMENT, tipo TEXT NOT NULL,"
    " demanda TEXT NOT NULL DEFAULT '', estado TEXT NOT NULL, checkpoint TEXT NOT NULL DEFAULT '{}',"
    " dono TEXT NOT NULL DEFAULT '', lease_ate TEXT NOT NULL DEFAULT '', criada TEXT NOT NULL,"
    " atualizada TEXT NOT NULL, motivo TEXT NOT NULL DEFAULT '')",
    "CREATE TABLE IF NOT EXISTS transicoes (id INTEGER PRIMARY KEY AUTOINCREMENT, execucao_id INTEGER NOT NULL,"
    " de TEXT NOT NULL, para TEXT NOT NULL, quando TEXT NOT NULL, quem TEXT NOT NULL,"
    " motivo TEXT NOT NULL DEFAULT '')",
    "CREATE TABLE IF NOT EXISTS outbox (id INTEGER PRIMARY KEY AUTOINCREMENT, execucao_id INTEGER,"
    " efeito TEXT NOT NULL, chave TEXT NOT NULL UNIQUE, entrega TEXT NOT NULL"
    " CHECK (entrega IN ('no_maximo_uma', 'pelo_menos_uma')), status TEXT NOT NULL DEFAULT 'pendente',"
    " tentativas INTEGER NOT NULL DEFAULT 0, dados TEXT NOT NULL DEFAULT '{}', criada TEXT NOT NULL,"
    " atualizada TEXT NOT NULL, erro TEXT NOT NULL DEFAULT '')",
    "CREATE TABLE IF NOT EXISTS reservas (id INTEGER PRIMARY KEY AUTOINCREMENT, execucao_id INTEGER,"
    " chave TEXT NOT NULL UNIQUE, estimado REAL NOT NULL, real REAL, status TEXT NOT NULL DEFAULT 'reservada',"
    " criada TEXT NOT NULL, atualizada TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS interruptores (nome TEXT PRIMARY KEY, ligado INTEGER NOT NULL, quando TEXT NOT NULL,"
    " quem TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS pulsos (servico TEXT PRIMARY KEY, em TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS travas (dia TEXT NOT NULL, servico TEXT NOT NULL, bloqueios INTEGER NOT NULL DEFAULT 0,"
    " lentas INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (dia, servico))",
    "CREATE TABLE IF NOT EXISTS vigia (servico TEXT PRIMARY KEY, atrasado INTEGER NOT NULL, desde TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS decisoes_politica (id INTEGER PRIMARY KEY AUTOINCREMENT, demanda TEXT NOT NULL,"
    " quando TEXT NOT NULL, aprova INTEGER NOT NULL, motivos TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS descobertas (origem TEXT NOT NULL, assunto TEXT NOT NULL, demanda TEXT NOT NULL,"
    " criada TEXT NOT NULL, PRIMARY KEY (origem, assunto))",
    "CREATE TABLE IF NOT EXISTS evidencias (id INTEGER PRIMARY KEY AUTOINCREMENT, demanda TEXT NOT NULL,"
    " fase TEXT NOT NULL, quando TEXT NOT NULL, dono TEXT NOT NULL, passa INTEGER NOT NULL, motivos TEXT NOT NULL,"
    " dados TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS envios_dono (agente TEXT NOT NULL, quando TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS orquestrador_espera (demanda TEXT PRIMARY KEY, motivo TEXT NOT NULL, quando TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS lote (demanda TEXT PRIMARY KEY, branch TEXT NOT NULL, estado TEXT NOT NULL,"
    " quando TEXT NOT NULL, resultado TEXT NOT NULL DEFAULT '')",
    "CREATE TABLE IF NOT EXISTS metadados (entidade TEXT NOT NULL, id TEXT NOT NULL, dados TEXT NOT NULL,"
    " atualizado TEXT NOT NULL, PRIMARY KEY (entidade, id))",
    "CREATE TABLE IF NOT EXISTS arquivos (sha256 TEXT PRIMARY KEY, mime TEXT NOT NULL, tamanho INTEGER NOT NULL,"
    " criado TEXT NOT NULL, quem TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS vinculos (sha256 TEXT NOT NULL, tipo TEXT NOT NULL CHECK (tipo IN ('chamado','demanda')),"
    " alvo TEXT NOT NULL, nome TEXT NOT NULL, criado TEXT NOT NULL, quem TEXT NOT NULL,"
    " PRIMARY KEY (sha256, tipo, alvo))",
    "CREATE TABLE IF NOT EXISTS chamados (id TEXT PRIMARY KEY, fornecedor TEXT NOT NULL, titulo TEXT NOT NULL,"
    " estado TEXT NOT NULL CHECK (estado IN ('aberto','em_andamento','resolvido','fechado')),"
    " projeto TEXT NOT NULL DEFAULT '', demanda TEXT NOT NULL DEFAULT '', criado TEXT NOT NULL,"
    " atualizado TEXT NOT NULL, quem TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS chamado_eventos (id INTEGER PRIMARY KEY AUTOINCREMENT, chamado TEXT NOT NULL,"
    " tipo TEXT NOT NULL CHECK (tipo IN ('criado','estado','comentario','artefato')),"
    " texto TEXT NOT NULL DEFAULT '', quando TEXT NOT NULL, quem TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS sessoes_claude (id TEXT PRIMARY KEY, projeto TEXT NOT NULL, worktree TEXT NOT NULL,"
    " branch TEXT NOT NULL, estado TEXT NOT NULL CHECK (estado IN ('parada','ativa','encerrada')),"
    " mensagens INTEGER NOT NULL DEFAULT 0, criada TEXT NOT NULL, atualizada TEXT NOT NULL, processo INTEGER,"
    " motivo TEXT NOT NULL DEFAULT '')",
    "CREATE TABLE IF NOT EXISTS eventos_sessao (id INTEGER PRIMARY KEY AUTOINCREMENT, sessao TEXT NOT NULL,"
    " tipo TEXT NOT NULL, quando TEXT NOT NULL, dados TEXT NOT NULL)",
)
_INDICES = (
    "CREATE INDEX IF NOT EXISTS eventos_sessao_sessao ON eventos_sessao (sessao, id)",
    "CREATE UNIQUE INDEX IF NOT EXISTS eventos_externo ON eventos (fonte, id_externo) WHERE id_externo IS NOT NULL",
    "CREATE INDEX IF NOT EXISTS transicoes_execucao ON transicoes (execucao_id)",
    "CREATE INDEX IF NOT EXISTS outbox_status ON outbox (status)",
)


def conectar(db_path: Path) -> sqlite3.Connection:
    c = sqlite3.connect(str(db_path), timeout=10)
    c.execute("PRAGMA journal_mode=WAL")
    return c


def _colunas(c: sqlite3.Connection, tabela: str) -> set[str]:
    return {r[1] for r in c.execute(f"PRAGMA table_info({tabela})")}


def _migrar_eventos(c: sqlite3.Connection) -> None:
    existentes = _colunas(c, "eventos")
    for coluna, tipo in (("fonte", "TEXT NOT NULL DEFAULT 'huggsos'"), ("id_externo", "TEXT"),
                         ("hash", "TEXT NOT NULL DEFAULT ''")):
        if coluna not in existentes:
            c.execute(f"ALTER TABLE eventos ADD COLUMN {coluna} {tipo}")


def _migrar_confirmacoes(c: sqlite3.Connection) -> None:
    if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='confirmacoes'").fetchone():
        return
    c.execute("INSERT INTO aprovacoes (codigo_hash, demanda, tipo, evento_id, versao, criada, expira,"
              " respondida_em, resposta, motivo) SELECT codigo_hash, demanda, tipo, evento_id, versao, criada,"
              " expira, respondida_em, resposta, motivo FROM confirmacoes")
    c.execute("DROP TABLE confirmacoes")


def preparar(db_path: Path) -> None:
    """Cria o que falta e migra o que é da fatia 1; rodar de novo não muda nada."""
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    c = conectar(db_path)
    try:
        with c:
            c.execute("BEGIN IMMEDIATE")
            existia_eventos = bool(c.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='eventos'").fetchone())
            for sql in _TABELAS:
                c.execute(sql)
            if existia_eventos:
                _migrar_eventos(c)
            _migrar_confirmacoes(c)
            for sql in _INDICES:
                c.execute(sql)
    finally:
        c.close()
