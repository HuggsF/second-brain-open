"""Executor de código (camada 4, Fase 7): leva a demanda em DEV a uma branch própria com o teste provado.

Desligado por padrão: só roda com `HUGGSOS_EXECUTOR_CODIGO=1`, e o orquestrador ainda precisa de um `Produtor`.
Cria o worktree `demanda/<id>` a partir da base, pede o código ao produtor, roda o teste de reprodução na base
(num segundo worktree, só com os arquivos de teste novos) e na branch, roda a suíte e chama o portão de DEV.
Passou: comita na branch; `correcao_direta` vai a DONE e entra no lote como `pronto`; as outras trilhas param em
REVIEW, à espera do juiz. Reprovou: a demanda fica em DEV e a terceira devolução bloqueia.

Nunca faz push, merge nem remove worktree. Todo subprocesso roda sem shell, com timeout e sem segredos no ambiente.
"""
from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Mapping, Protocol

from core import evidencias, portoes
from core.demand_lifecycle import MissingArtefactError, Phase
from core.nucleo import banco
from core.portoes import Parecer
from core.sync_lock import SyncBusy, sync_lock

ATOR = "executor"
FASE = "dev"
MAX_DEVOLUCOES = 3
TIMEOUT_GIT = 120
TIMEOUT_TESTES = 600  # 10 min
MAX_SAIDA = 2000
OCUPADO = "outro processo do executor está com esta demanda"
# nome com cara de segredo (o mesmo critério do agente headless do second-brain): parte separada por "_"
_PARTES_SEGREDO = frozenset({"PASS", "PASSWD", "PASSWORD", "PASSPHRASE", "AUTH", "AUTHORIZATION", "SECRET", "SECRETS",
                             "TOKEN", "CREDENTIAL", "CREDENTIALS", "APIKEY", "KEY", "KEYS", "JWT", "ACCESSKEY", "COOKIE",
                             "PAT", "PWD", "AUTHTOKEN", "ACCESSTOKEN", "SSHPASS", "PRIVATEKEY", "SECRETKEY"})
_PARTES_CAMINHO = frozenset({"PATH", "FILE", "DIR"})  # SSH_KEY_PATH é caminho, não segredo
_CREDENCIAL_EM_URL = re.compile(r"://[^/@\s]+@")
_MANTER = frozenset({"SSH_AUTH_SOCK"})  # caminho do socket do agente SSH: o push do merge precisa dele


class Produtor(Protocol):
    """Quem escreve o código (teste novo e correção) no worktree.

    Nenhuma implementação real nesta fase: ela só entra com a Fase 0 (um provedor ZDR que produza código).
    """

    def produzir(self, worktree: Path, demanda: dict) -> None: ...


class ExecutorFalhou(Exception):
    """Um passo de git do executor falhou; a mensagem vai ao parecer."""


def ligado(environ: Mapping[str, str] = os.environ) -> bool:
    return environ.get("HUGGSOS_EXECUTOR_CODIGO") == "1"


def ambiente(environ: Mapping[str, str] = os.environ) -> dict[str, str]:
    """O ambiente do subprocesso sem nada que pareça segredo (pelo nome ou por credencial numa URL)."""
    saida = {}
    for nome, valor in environ.items():
        partes = [re.sub(r"\d+$", "", p) for p in nome.upper().split("_")]
        segredo = (nome.upper() not in _MANTER and partes[-1] not in _PARTES_CAMINHO
                   and not _PARTES_SEGREDO.isdisjoint(partes))
        if not segredo and not _CREDENCIAL_EM_URL.search(valor or ""):
            saida[nome] = valor
    return saida


def rodar(cmd: list[str], cwd: Path, timeout: int) -> tuple[int, str]:
    """(código, saída e erro juntos); timeout ou programa ausente viram código -1, sem exceção."""
    try:
        r = subprocess.run(cmd, cwd=str(cwd), env=ambiente(), capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired:
        return -1, f"timeout de {timeout}s"
    except OSError as exc:
        return -1, f"não rodou ({type(exc).__name__})"
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def git(cwd: Path, *args: str) -> str:
    rc, saida = rodar(["git", *args], cwd, TIMEOUT_GIT)
    if rc != 0:
        raise ExecutorFalhou(f"git {args[0]} falhou: {saida.strip()[-300:]}")
    return saida


def _cauda(texto: str) -> str:
    return texto[-MAX_SAIDA:]


def _eh_teste(caminho: str) -> bool:
    p = PurePosixPath(caminho)
    return (bool({"tests", "test", "__tests__"} & set(p.parts[:-1])) or p.name.startswith("test_")
            or p.stem.endswith("_test") or ".test." in p.name or ".spec." in p.name)


def _worktree(repo: Path, caminho: Path, *args: str) -> None:
    if not caminho.exists():
        caminho.parent.mkdir(parents=True, exist_ok=True)
        git(repo, "worktree", "add", *args)


def _preparar(repo: Path, raiz: Path, id: str, base: str) -> tuple[Path, Path, str]:
    """Worktree da branch, worktree da base e o merge-base dos dois; na devolução, os mesmos são reaproveitados.

    Nunca removidos. A comparação é com o merge-base, não com a ponta da base: se a base andou depois da primeira
    tentativa, os commits novos dela não entram no diff da demanda.
    """
    branch, wt, wt_base = f"demanda/{id}", raiz / id, raiz / f"{id}-base"
    existe = subprocess.run(["git", "-C", str(repo), "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}"],
                            env=ambiente(), capture_output=True, timeout=TIMEOUT_GIT).returncode == 0
    if existe:
        _worktree(repo, wt, str(wt), branch)
    else:
        _worktree(repo, wt, "-b", branch, str(wt), base)
    ponto = git(wt, "merge-base", base, "HEAD").strip()
    _worktree(repo, wt_base, "--detach", str(wt_base), ponto)
    git(wt_base, "checkout", "--force", "--detach", ponto)
    git(wt_base, "clean", "-fdq")  # só o worktree de rascunho da base: tira os testes copiados da vez anterior
    return wt, wt_base, ponto


def _devolver(svc, db_path: Path, id: str, parecer: Parecer, agora: datetime) -> None:
    reprovadas = sum(1 for e in evidencias.da_demanda(db_path, id) if e["fase"] == FASE and not e["passa"])
    if reprovadas >= MAX_DEVOLUCOES:
        motivo = "; ".join(parecer.motivos)
        svc.block_demand(id, waiting_on=f"{MAX_DEVOLUCOES} devoluções no portão de dev: {motivo}"[:300],
                         next_action="mantenedor revê a demanda", actor=ATOR, reason=motivo[:1000])


def _por_no_lote(db_path: Path, id: str, branch: str, agora: datetime) -> None:
    c = banco.conectar(db_path)
    try:
        with c:
            c.execute("INSERT INTO lote (demanda, branch, estado, quando) VALUES (?, ?, 'pronto', ?)"
                      " ON CONFLICT(demanda) DO UPDATE SET branch = excluded.branch, estado = 'pronto',"
                      " quando = excluded.quando, resultado = ''", (id, branch, agora.isoformat(timespec="seconds")))
    finally:
        c.close()


def trava(db_path: Path, demanda_id: str) -> Path:
    return Path(db_path).parent / "travas" / f"executor-{demanda_id}.lock"


def executar(svc, db_path: Path, demanda_id: str, agora: datetime, *, repo: Path, base: str,
             comando_testes: list[str], produtor: Produtor) -> Parecer:
    """Uma vez do executor numa demanda em DEV; devolve o parecer do portão (gravado em `evidencias`).

    Sob a trava da demanda: outro processo com ela, sai sem fazer nada e devolve o motivo OCUPADO (não é devolução).
    """
    try:
        with sync_lock(trava(db_path, demanda_id)):
            return _executar(svc, db_path, demanda_id, agora, repo=repo, base=base, comando_testes=comando_testes,
                             produtor=produtor)
    except SyncBusy:
        return Parecer(False, [OCUPADO])


def _executar(svc, db_path: Path, demanda_id: str, agora: datetime, *, repo: Path, base: str,
              comando_testes: list[str], produtor: Produtor) -> Parecer:
    d = svc.get_demand(demanda_id)
    art = dict(d.artefacts or {})
    triagem = art.get("triagem") if isinstance(art.get("triagem"), dict) else {}
    trilha = str(triagem.get("trilha") or "")
    repo, branch = Path(repo), f"demanda/{demanda_id}"
    raiz = Path(os.environ.get("HUGGSOS_WORKTREES") or Path(db_path).parent / "worktrees")
    extra: list[str] = []
    ev: dict = {}
    arquivos, numstat, diff = [], [], ""
    try:
        wt, wt_base, ponto = _preparar(repo, raiz, demanda_id, base)
        produtor.produzir(wt, {"id": d.id, "titulo": d.title, "descricao": d.description or "", "trilha": trilha,
                               "artefatos": art})
        git(wt, "add", "-A")  # antes dos testes: o que eles gerarem (cache, bytecode) fica fora do commit
        arquivos = [a for a in git(wt, "diff", "--cached", "--name-only", ponto).splitlines() if a.strip()]
        numstat = [[p[2], int(p[0]) if p[0].isdigit() else 0, int(p[1]) if p[1].isdigit() else 0]
                   for p in (l.split("\t") for l in git(wt, "diff", "--cached", "--numstat", ponto).splitlines())
                   if len(p) == 3]
        diff = git(wt, "diff", "--cached", ponto)
        testes = [a for a in arquivos if _eh_teste(a)]
        repro = art.get("teste_reproducao") if isinstance(art.get("teste_reproducao"), dict) else {}
        comando = shlex.split(str(repro.get("comando") or "")) or ([*comando_testes, *testes] if testes else [])
        if not arquivos:
            extra.append("o produtor não mudou nada")
        if not comando:
            extra.append("sem teste_reproducao.comando nem teste novo no diff")
        else:
            for rel in testes:  # a base recebe só os testes: o código continua o da base
                if (wt / rel).is_file():
                    (wt_base / rel).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(wt / rel, wt_base / rel)
            rc_antes, antes = rodar(comando, wt_base, TIMEOUT_TESTES)
            rc_depois, depois = rodar(comando, wt, TIMEOUT_TESTES)
            rc_suite, suite = rodar(list(comando_testes), wt, TIMEOUT_TESTES)
            if rc_antes == 0:
                extra.append("não reproduz: o teste de reprodução já passa na base")
            if rc_depois != 0:
                extra.append("o teste de reprodução não passa na branch")
            criterio = art.get("criterio_sucesso") if isinstance(art.get("criterio_sucesso"), dict) else {}
            ev = {"comandos": [shlex.join(comando) + " (base)", shlex.join(comando) + " (branch)",
                               shlex.join(comando_testes) + " (suíte)"],
                  "antes": _cauda(antes), "depois": _cauda(depois), "suite_verde": rc_suite == 0,
                  "suite": _cauda(suite),
                  "metrica": (f"{criterio.get('metrica')}: {criterio.get('linha_base')} → {criterio.get('alvo')}"
                              if criterio.get("metrica") else "")}
    except Exception as exc:  # git, produtor ou worktree: a vez reprova e conta como devolução
        extra.append(str(exc)[:500] if isinstance(exc, ExecutorFalhou) else f"executor falhou ({type(exc).__name__})")
    gate = portoes.portao_dev(ev, art.get("plano"), arquivos, diff)
    parecer = portoes.com_evidencia(Parecer(gate.passa and not extra, extra + gate.motivos), ev)
    if parecer.passa:
        # só comita o que passou: nenhum segredo nem diff fora do plano entra no histórico da branch
        try:
            git(wt, "commit", "-q", "-m", f"fix({demanda_id}): {d.title}"[:200])
        except ExecutorFalhou as exc:
            parecer = Parecer(False, [str(exc)[:500]])
    # o diff em si não vai à evidência: ele pode ter o segredo que o portão barrou
    evidencias.gravar(db_path, demanda_id, FASE, ATOR, parecer,
                      {"evidencia": ev, "arquivos": numstat, "branch": branch, "trilha": trilha}, agora)
    if not parecer.passa:
        _devolver(svc, db_path, demanda_id, parecer, agora)
        return parecer
    svc.update_artefact(demanda_id, "evidence", {**ev, "branch": branch})
    svc.transition(demanda_id, Phase.REVIEW, actor=ATOR, reason="portão de dev passou")
    if trilha == "correcao_direta":  # sem a Fase 0 não há juiz: REVIEW é só o portão de DEV
        try:
            svc.transition(demanda_id, Phase.DONE, actor=ATOR, reason="correcao_direta com teste provado")
        except MissingArtefactError:
            return Parecer(True, ["passou, mas REVIEW → DONE pediu artefato: fica em REVIEW"])
        _por_no_lote(db_path, demanda_id, branch, agora)
    return parecer
