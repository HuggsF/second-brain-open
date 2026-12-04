"""Sessões do Claude Code: um worktree por sessão e um processo `claude -p` (num contêiner) por mensagem.

A primeira mensagem passa `--session-id`; as outras, `--resume`. Uma sessão `ativa` por vez em todo o banco: o
estado é tomado com `BEGIN IMMEDIATE` antes de abrir o processo e volta a `parada` quando a saída acaba, por
qualquer motivo. O executor (quem roda o argv) é injetado; o token vem de `token()` só na hora de abrir o processo.
"""
from __future__ import annotations

import json
import logging
import os
import uuid
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Callable, Iterator, Protocol

from core.executor_codigo import ambiente, git
from core.nucleo import banco
from core.sessoes_claude.comando import Montagens, comando, nome_conteiner
from core.sessoes_claude.eventos import Evento, traduzir
from core.tracing import mask_sensitive

MCP_CONFIG = PurePosixPath("/sockets/mcp.json")
IMAGEM = "localhost/huggsos-claude:latest"
MAX_ERRO = 500
TEMPO_MAX_S = 1800
_OCULTO = "[token]"


class SessaoOcupada(Exception):
    """Há uma sessão `ativa`; a mensagem não abre processo."""


class SessaoInexistente(Exception):
    pass


class SemToken(Exception):
    pass


class Executor(Protocol):
    def rodar(self, argv: list[str], env: dict[str, str]) -> Iterator[str]:
        """As linhas da saída do processo. Fechar o iterador (`close()`) tem de encerrar o processo."""

    def parar(self, nome: str) -> None: ...


def _agora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class ServicoSessoes:
    def __init__(self, db_path: Path, repo: Path, raiz: Path, executor: Executor, token: Callable[[], str], *,
                 imagem: str = IMAGEM, ferramentas: list[str] | None = None, tempo_max: int = TEMPO_MAX_S) -> None:
        self.db_path, self.repo, self.raiz = Path(db_path), Path(repo), Path(raiz)
        self.executor, self.token = executor, token
        self.imagem, self.ferramentas, self.tempo_max = imagem, list(ferramentas or []), tempo_max
        banco.preparar(self.db_path)
        self._recuperar()

    def _recuperar(self) -> None:
        """Na partida, nenhuma mensagem está em curso: a `ativa` que sobrou é de um lançador que caiu."""
        motivo = "lançador reiniciado"
        c = banco.conectar(self.db_path)
        try:
            with c:
                c.execute("BEGIN IMMEDIATE")
                ids = [i for (i,) in c.execute("SELECT id FROM sessoes_claude WHERE estado = 'ativa'")]
                for sessao_id in ids:
                    c.execute("UPDATE sessoes_claude SET estado = 'parada', processo = NULL, motivo = ?, atualizada = ?"
                              " WHERE id = ? AND estado = 'ativa'", (motivo, _agora(), sessao_id))
                    c.execute("INSERT INTO eventos_sessao (sessao, tipo, quando, dados) VALUES (?, 'erro', ?, ?)",
                              (sessao_id, _agora(), json.dumps({"erro": motivo}, ensure_ascii=False)))
        finally:
            c.close()
        for sessao_id in ids:  # o contêiner da mensagem pode ter sobrevivido ao lançador
            try:
                self.executor.parar(nome_conteiner(sessao_id))
            except Exception as exc:  # podman ausente ou lento não pode impedir a partida; só o tipo vai ao log
                logging.getLogger(__name__).warning("não parou o contêiner da sessão %s (%s)", sessao_id, type(exc).__name__)

    def _montagens(self, sessao_id: str) -> Montagens:
        return Montagens(self.raiz / "worktrees" / sessao_id, self.raiz / "estado" / sessao_id,
                         self.raiz / "sockets")

    def abrir(self, projeto: str, base: str) -> str:
        sessao_id = str(uuid.uuid4())  # o `--session-id` do claude exige um UUID
        m, branch = self._montagens(sessao_id), f"sessao/{sessao_id}"
        m.worktree.parent.mkdir(parents=True, exist_ok=True)
        git(self.repo, "worktree", "add", "-b", branch, str(m.worktree), base)
        m.estado.mkdir(parents=True, exist_ok=True)
        agora = _agora()
        c = banco.conectar(self.db_path)
        try:
            with c:
                c.execute("INSERT INTO sessoes_claude (id, projeto, worktree, branch, estado, criada, atualizada)"
                          " VALUES (?, ?, ?, ?, 'parada', ?, ?)", (sessao_id, projeto, str(m.worktree), branch,
                                                                    agora, agora))
        finally:
            c.close()
        return sessao_id

    def _tomar(self, sessao_id: str) -> tuple[bool, str]:
        """Marca a sessão `ativa` e devolve (primeira mensagem?, token); recusa sem tocar em nada se não puder."""
        c = banco.conectar(self.db_path)
        try:
            with c:
                c.execute("BEGIN IMMEDIATE")
                linha = c.execute("SELECT mensagens FROM sessoes_claude WHERE id = ?", (sessao_id,)).fetchone()
                if linha is None:
                    raise SessaoInexistente(sessao_id)
                if c.execute("SELECT 1 FROM sessoes_claude WHERE estado = 'ativa'").fetchone():
                    raise SessaoOcupada(sessao_id)
                token = (self.token() or "").strip()
                if not token:
                    raise SemToken("token do Claude Code ausente ou vazio")
                c.execute("UPDATE sessoes_claude SET estado = 'ativa', motivo = '', atualizada = ? WHERE id = ?",
                          (_agora(), sessao_id))
        finally:
            c.close()
        return linha[0] == 0, token

    def _atualizar(self, sessao_id: str, sql: str, *params) -> None:
        c = banco.conectar(self.db_path)
        try:
            with c:
                c.execute(f"UPDATE sessoes_claude SET {sql}, atualizada = ? WHERE id = ?", (*params, _agora(), sessao_id))
        finally:
            c.close()

    def _gravar(self, sessao_id: str, evento: Evento, token: str) -> Evento:
        """Grava e devolve o evento com o token trocado: o que sai pelo fluxo é o mesmo que fica no banco."""
        dados = json.dumps(evento.dados, ensure_ascii=False, default=str).replace(token, _OCULTO)
        c = banco.conectar(self.db_path)
        try:
            with c:
                c.execute("INSERT INTO eventos_sessao (sessao, tipo, quando, dados) VALUES (?, ?, ?, ?)",
                          (sessao_id, evento.tipo, _agora(), dados))
        finally:
            c.close()
        return replace(evento, dados=json.loads(dados))

    def enviar(self, sessao_id: str, mensagem: str) -> Iterator[Evento]:
        primeira, token = self._tomar(sessao_id)
        final, saida = False, None
        try:
            try:
                env = ambiente(os.environ)
                env.pop("ANTHROPIC_API_KEY", None)  # com ela, `-p` usa a chave e não a assinatura
                env["CLAUDE_CODE_OAUTH_TOKEN"] = token
                argv = comando(sessao_id, self._montagens(sessao_id), mensagem, primeira=primeira,
                               imagem=self.imagem, ferramentas=self.ferramentas, mcp_config=MCP_CONFIG,
                               tempo_max=self.tempo_max)
                saida = self.executor.rodar(argv, env)
                for linha in saida:
                    if not linha.strip():
                        continue
                    try:
                        evento = traduzir(linha)
                    except Exception as exc:  # uma linha ruim não derruba a sessão (Review Focus 5)
                        evento = Evento("desconhecido", {"erro": f"tradução falhou ({type(exc).__name__})"})
                    if evento.tipo == "inicio":
                        self._atualizar(sessao_id, "mensagens = mensagens + 1")  # a sessão existe no claude
                    elif evento.tipo == "limite_uso":
                        self._atualizar(sessao_id, "motivo = ?", f"sem cota até {evento.dados.get('volta')}")
                    final = final or evento.final
                    yield self._gravar(sessao_id, evento, token)
                erro = None if final else "o processo terminou sem resultado"
            except Exception as exc:
                erro = mask_sensitive(f"{type(exc).__name__}: {exc}".replace(token, _OCULTO))[:MAX_ERRO]
            if erro:
                yield self._gravar(sessao_id, Evento("erro", {"erro": erro}, sessao_id, True), token)
        except GeneratorExit:  # quem consome fechou o fluxo; não dá mais para devolver, só gravar
            if not final:
                self._gravar(sessao_id, Evento("erro", {"erro": "consumidor desconectou"}, sessao_id, True), token)
            raise
        finally:  # fim, limite, erro ou quem consome parou de ler
            try:
                if not final and saida is not None:  # sem evento final o processo pode estar vivo
                    if hasattr(saida, "close"):
                        saida.close()
                    self.executor.parar(nome_conteiner(sessao_id))
            finally:
                self._atualizar(sessao_id, "estado = 'parada', processo = NULL")

    def interromper(self, sessao_id: str) -> None:
        self._existe(sessao_id)
        self.executor.parar(nome_conteiner(sessao_id))
        self._atualizar(sessao_id, "estado = 'parada', processo = NULL")

    def _existe(self, sessao_id: str) -> None:
        c = banco.conectar(self.db_path)
        try:
            if not c.execute("SELECT 1 FROM sessoes_claude WHERE id = ?", (sessao_id,)).fetchone():
                raise SessaoInexistente(sessao_id)
        finally:
            c.close()

    def eventos(self, sessao_id: str, desde: int = 0) -> list[dict]:
        self._existe(sessao_id)
        c = banco.conectar(self.db_path)
        try:
            linhas = c.execute("SELECT id, tipo, quando, dados FROM eventos_sessao WHERE sessao = ? AND id > ?"
                               " ORDER BY id", (sessao_id, desde)).fetchall()
        finally:
            c.close()
        return [{"id": i, "tipo": t, "quando": q, "dados": json.loads(d)} for i, t, q, d in linhas]
