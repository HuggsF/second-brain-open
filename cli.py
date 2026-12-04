import sys
import os
import re
import json
import math
import socket
import sqlite3
from pathlib import Path

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

from config import settings

try:
    from dotenv import load_dotenv
    if settings.env_file.exists():
        load_dotenv(settings.env_file, override=False)
except ImportError:
    pass  # python-dotenv ausente: segue só com o ambiente do processo

import click
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
import httpx

from core import tracing
from core import evidence as evidence_core
from core import ficha as ficha_core
from core.sessoes_claude import cliente as lancador_cliente
from core.indice_texto import IndiceTexto
from core.evidence_store import EvidenceStore, EvidenceStoreError

console = Console(force_terminal=True)

@click.group()
def cli():
    """Second Brain CLI para Desenvolvedores"""
    pass

@cli.command()
@click.option("--rebuild", "do_rebuild", is_flag=True, help="Reconstrói o índice inteiro do Vault")
@click.option("--yes", "assume_yes", is_flag=True, help="Aceito e ignorado (compatibilidade com chamadas antigas)")
def sync(do_rebuild, assume_yes):
    """Sincroniza o Vault com o índice de busca."""
    banner = "Reconstruindo o índice do Vault..." if do_rebuild else "Sincronizando o Vault..."
    console.print(f"[bold yellow][*] {banner}[/bold yellow]")
    try:
        from core.sync_lock import SyncBusy
        from ingestion.sync import ReconstrucaoAbortada, SyncEngine
    except Exception as e:
        console.print(f"[bold red]Erro ao sincronizar:[/bold red] {e}")
        raise SystemExit(1)
    try:
        engine = SyncEngine()
        if do_rebuild:
            result = engine.rebuild(verbose=True)
            console.print(Panel(
                f"[bold green]Status da Reconstrução:[/bold green]\n"
                f"• Arquivos: {result['files']}\n"
                f"• Blocos: {result['chunks']}\n"
                f"• Esquema: {result['esquema']}",
                title="Reconstrução Concluída",
                border_style="green"
            ))
            return
        result = engine.sync_vault(verbose=True)
        console.print(Panel(
            f"[bold green]Status da Sincronização:[/bold green]\n"
            f"• Arquivos Novos: {result['added']}\n"
            f"• Arquivos Modificados: {result['modified']}\n"
            f"• Arquivos Removidos: {result['deleted']}\n"
            f"• Blocos Indexados: {result['chunks_indexed']}\n"
            f"• Falhas: {result.get('failed', 0)}",
            title="Sincronização Concluída" if not result.get("failed") else "Sincronização com falhas",
            border_style="green" if not result.get("failed") else "red"
        ))
        if result.get("failed"):
            raise SystemExit(1)
    except SystemExit:
        raise
    except SyncBusy:
        click.echo("Outro sync está em andamento.")
        raise SystemExit(1)
    except ReconstrucaoAbortada as e:
        click.echo("Reconstrução abortada: nenhum índice foi gravado ou alterado. Notas ilegíveis:")
        for arquivo in e.arquivos:
            click.echo(f"  {arquivo}")
        click.echo("Corrija ou remova essas notas (precisam ser texto UTF-8) e rode o sync de novo.")
        raise SystemExit(1)
    except FileNotFoundError as e:
        click.echo(f"{e}")
        click.echo("Crie a pasta ou aponte outra com a variável BRAIN_VAULT_DIR.")
        raise SystemExit(1)
    except Exception as e:
        console.print(f"[bold red]Erro ao sincronizar:[/bold red] {e}")
        raise SystemExit(1)

def _vault_ou_sai() -> None:
    if not settings.vault_dir.is_dir():
        click.echo(f"Pasta do vault não encontrada: {settings.vault_dir}")
        click.echo("Crie a pasta ou aponte outra com a variável BRAIN_VAULT_DIR.")
        raise SystemExit(1)


def _indice_ou_sai() -> IndiceTexto:
    """Índice pronto para leitura, ou mensagem do que fazer e saída 1."""
    indice = IndiceTexto()
    if not indice.caminho.exists():
        click.echo(f"Índice de busca não encontrado em {indice.caminho}. Rode 'cli.py sync'.")
        raise SystemExit(1)
    try:
        integro = indice.verificar()
    except Exception:
        click.echo(f"Não foi possível abrir o índice de busca em {indice.caminho}.")
        click.echo("Confira o caminho (variável BRAIN_INDEX_PATH) e rode 'cli.py sync --rebuild'.")
        raise SystemExit(1)
    if not integro:
        click.echo(f"Índice de busca em {indice.caminho}: Corrompido. Rode 'cli.py sync --rebuild'.")
        raise SystemExit(1)
    return indice


_MOTIVO_SEM_GERADOR = {
    "budget_daily": "orçamento do dia esgotado",
    "budget_monthly": "orçamento do mês esgotado",
    "profile_not_found": "perfil não encontrado ou inválido",
    "local_unavailable": "o servidor local de modelos não respondeu",
}


def _mostrar_lacunas(gaps) -> None:
    from core.citations import GAP_EMPTY_INDEX
    for gap in gaps:
        click.echo(gap)
        if gap == GAP_EMPTY_INDEX:
            click.echo("Rode 'cli.py sync' para indexar o vault.")


def _mostrar_fontes(sources) -> None:
    for src in sources:
        click.echo(f"{src['score']:8.2f}  {src['file_path']}  |  {src['section']}  |  linhas {src['line_start']}-{src['line_end']}")


@cli.command()
@click.argument("pergunta")
@click.option("--category", default=None, help="Filtrar por categoria (a pasta da nota dentro do vault)")
@click.option("--limite", default=5, type=click.IntRange(1, 50), show_default=True, help="Quantos trechos devolver")
def buscar(pergunta: str, category: str, limite: int):
    """Busca trechos do vault no índice de texto, sem chamar modelo nenhum."""
    _vault_ou_sai()
    indice = _indice_ou_sai()
    try:
        from core.retriever import BrainRetriever
        result = BrainRetriever(store=indice).query(pergunta, limit=limite, category=category)
    except Exception as e:
        click.echo(f"Erro na busca: {e}")
        raise SystemExit(1)
    if result["sources"]:
        click.echo("relevância  arquivo  |  seção  |  linhas")
        _mostrar_fontes(result["sources"])
    else:
        click.echo("Nada encontrado.")
    _mostrar_lacunas(result["gaps"])


@cli.command()
@click.argument("question")
@click.option("--category", default=None, help="Filtrar por categoria (a pasta da nota dentro do vault)")
def ask(question: str, category: str):
    """Busca no índice de texto e gera a resposta pela cadeia de provedores do perfil."""
    _vault_ou_sai()
    indice = _indice_ou_sai()
    try:
        from core.retriever import BrainRetriever
        result = BrainRetriever(store=indice).answer(question, category=category)
    except Exception as e:
        click.echo(f"Erro na consulta: {e}")
        raise SystemExit(1)
    if result["status"] == "ok":
        console.print(Panel(result["answer"], title="[bold green]Resposta[/bold green]", border_style="cyan"))
        quem = result["provider"] or f"servidor local ({result['model']})"
        click.echo(f"Gerado por: {quem} · custo US$ {result['cost_usd']:.4f}")
    else:
        click.echo(result["answer"])
    if result["status"] == "sem_gerador":
        motivo = result["motivo"]
        click.echo(f"Resposta não gerada: {_MOTIVO_SEM_GERADOR.get(motivo) or f'nenhum provedor respondeu ({motivo})'}.")
    _mostrar_lacunas(result["gaps"])
    if result["sources"]:
        click.echo("Fontes: relevância  arquivo  |  seção  |  linhas")
        _mostrar_fontes(result["sources"])
    if result["status"] == "sem_gerador":
        click.echo("Confira o perfil e o orçamento com 'cli.py budget' e, se usa o servidor local de modelos, "
                   "o endereço em OLLAMA_URL. 'cli.py buscar' não precisa de modelo.")
        raise SystemExit(1)


@cli.command()
def status():
    """Exibe o estado do índice de busca e do vault (sem consultar a rede)."""
    click.echo("Diagnóstico do Second Brain")
    if sqlite3.sqlite_version_info < (3, 43, 0):
        click.echo(f"SQLite: {sqlite3.sqlite_version} (o índice de busca pede 3.43 ou mais novo)")
    try:
        indice = IndiceTexto()
        integro = indice.verificar()
        stats = indice.estatisticas() if integro else {}
    except Exception as e:
        click.echo(f"Índice de busca: Erro — não foi possível ler o índice: {e}")
    else:
        if not integro:
            click.echo("Índice de busca: Corrompido — rode 'cli.py sync'")
        elif stats.get("points_count"):
            click.echo(
                f"Índice de busca: Pronto — {stats['points_count']} trechos em {stats['arquivos']} notas, "
                f"esquema {stats['esquema']}, construído em {stats['construido_em']}"
            )
        else:
            click.echo("Índice de busca: Vazio — rode 'cli.py sync'")
    if settings.vault_dir.is_dir():
        total_md = len(list(settings.vault_dir.rglob("*.md")))
        click.echo(f"Vault Markdown: Ativo — {total_md} documentos em {settings.vault_dir}")
    else:
        click.echo(f"Vault Markdown: Ausente — {settings.vault_dir} (aponte outro com BRAIN_VAULT_DIR)")
    click.echo(f"Servidor de modelos local (opcional, para ask e task): configurado em {settings.ollama_url}, não verificado")
    click.echo("Cadeia de provedores e orçamento: veja 'cli.py budget'")


@cli.command()
@click.option("--chat-model", default=settings.chat_model, help="Modelo de conversa a ser baixado")
def pull_models(chat_model: str):
    """Baixa o modelo de conversa no servidor local de modelos (usado só pelo ask)."""
    console.print(f"[bold cyan]Solicitando o modelo '{chat_model}' ao servidor local de modelos...[/bold cyan]")
    try:
        with httpx.Client(timeout=600.0) as client:
            with client.stream("POST", f"{settings.ollama_url}/api/pull", json={"name": chat_model}) as resp:
                if resp.status_code == 200:
                    for line in resp.iter_lines():
                        if line:
                            console.print(f"[dim]{line}[/dim]")
                    console.print(f"[bold green]Modelo '{chat_model}' pronto para uso.[/bold green]")
                else:
                    console.print(f"[bold red]Falha ao baixar o modelo {chat_model}: HTTP {resp.status_code}[/bold red]")
    except Exception as e:
        console.print(f"[bold red]Erro ao conectar ao servidor local de modelos:[/bold red] {e}")


def _trace_log_path():
    return tracing.TRACE_LOG


def _by_start(records: list) -> list:
    """A call is written when it ends but stamped with when it started; order by that stamp
    (stable; at an equal stamp the call precedes its children), so a call is listed before the
    child events that happened inside it."""
    return sorted(records, key=lambda r: (str(r.get("ts", "")), 1 if r.get("parent_span_id") else 0))


def _trace_line(record: dict, with_trace_id: bool = False) -> str:
    """One metadata-only line per record; argument values are never printed."""
    duration = record.get("duration_ms")
    parts = [
        str(record.get("ts", "")),
        (str(record.get("trace_id", ""))[:8] if with_trace_id else ""),
        str(record.get("server", "")),
        str(record.get("tool", "")),
        str(record.get("event", "")),
        str(record.get("status", "")),
        (f"{duration}ms" if duration is not None else ""),
        (f"task={record['task_label']}" if record.get("task_label") else ""),
    ]
    line = "  ".join(p for p in parts if p)
    return ("  " + line) if record.get("parent_span_id") else line


@cli.command()
@click.argument("trace_id", required=False)
@click.option("--recent", "recent", type=int, default=None, help="Lista os últimos N registos (padrão 20 sem TRACE_ID)")
def trace(trace_id, recent):
    """Mostra a cadeia de chamadas MCP de uma tarefa (TRACE_ID) ou os registos mais recentes."""
    path = _trace_log_path()
    if trace_id and recent is not None:
        raise click.UsageError("use TRACE_ID ou --recent, não ambos")
    if trace_id:
        if not re.fullmatch(r"[0-9a-f]{32}", trace_id):
            click.echo("Identificador inválido: esperado 32 caracteres hexadecimais minúsculos.")
            raise SystemExit(1)
        records = _by_start(tracing.read_trace(trace_id, path))
        if not records:
            click.echo(f"Nenhum registo para {trace_id}")
            raise SystemExit(1)
        for record in records:
            click.echo(_trace_line(record))
        return
    records = _by_start(tracing.read_recent(20 if recent is None else recent, path))
    if not records:
        click.echo("Registo vazio: nenhuma chamada MCP registada.")
        return
    for record in records:
        click.echo(_trace_line(record, with_trace_id=True))


_NO_EVIDENCE = "sem evidência ainda"


def _evidence_context():
    """(definitions, execution store, seed file); a function so tests can replace it."""
    return (evidence_core.load_definitions(), EvidenceStore(),
            settings.base_dir / "evidence" / "seed-executions.json")


def _execution_line(row: dict) -> str:
    trace = f"trace={str(row['trace_id'])[:8]}" if row.get("trace_id") else ""
    summary = str(row.get("summary", ""))[:120]
    return "    " + "  ".join(p for p in (row["ts"], row["result"], row["source"], row["environment"], trace, summary) if p)


@cli.command()
@click.argument("rule_id", required=False)
@click.option("--lint", "do_lint", is_flag=True, help="Verifica regras, playbooks e execuções; sai com 1 se houver problemas")
@click.option("--import-seed", "do_import", is_flag=True, help="Importa as execuções históricas de evidence/seed-executions.json")
def evidence(rule_id, do_lint, do_import):
    """Árvore de evidências: regras, playbooks e execuções (sem argumentos lista as regras)."""
    if sum(bool(x) for x in (rule_id, do_lint, do_import)) > 1:
        raise click.UsageError("use apenas um entre RULE_ID, --lint e --import-seed")
    try:
        defs, store, seed_path = _evidence_context()
        if do_lint:
            problems = evidence_core.lint(defs, store)
            for problem in problems:
                click.echo(problem)
            if not problems:
                click.echo("sem problemas")
            raise SystemExit(1 if problems else 0)
        if do_import:
            added, skipped = evidence_core.import_seed(defs, store, seed_path)
            click.echo(f"Execuções importadas: {added}; ignoradas: {skipped}")
            return
        if rule_id:
            data = evidence_core.rule_evidence(defs, store, rule_id, 5)
            if "error" in data:
                click.echo(data["error"])
                raise SystemExit(1)
            rule = data["rule"]
            click.echo(f"{rule['id']}  {rule['status']}  {rule['title']}")
            click.echo(f"  origem: {rule['source']}")
            for playbook in data["playbooks"]:
                click.echo(f"  {playbook['id']}  {playbook['status']}  {playbook['environment']}  {playbook['kind']}  {playbook['title']}")
                for row in playbook["executions"]:
                    click.echo(_execution_line(row))
                if playbook.get("note"):
                    click.echo(f"    {playbook['note']}")
            return
        for rule in evidence_core.list_rules(defs, store):
            parts = []
            for playbook_id in rule["playbooks"]:
                latest = rule["playbook_latest"][playbook_id]
                parts.append(f"{playbook_id}={latest['result']}({latest['environment']})" if latest else f"{playbook_id}={_NO_EVIDENCE}")
            click.echo(f"{rule['id']}  {rule['status']}  {rule['title']}  [{rule['state']}]  luz={rule['light']}  " + "  ".join(parts))
    except (EvidenceStoreError, ValueError) as exc:
        click.echo(f"Erro: {exc}")
        raise SystemExit(1)


_TASK_EXIT = {"ok": 0, "escalate": 2, "budget_exceeded": 3}
_GOLDEN_LOCAL_TASKS = Path(__file__).parent / "tests" / "golden_dataset_local_tasks.json"


def _read_text_file(path: str) -> str:
    try:
        return Path(path).read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        raise click.ClickException(f"arquivo não está em UTF-8: {path}") from None


def _task_text(text, file_path):
    if (text is None) == (file_path is None):
        raise click.UsageError("informe exatamente um entre TEXT e --file")
    return text if text is not None else _read_text_file(file_path)


_budget_tracker_singleton = None
_budget_tracker_no_config = False  # True only when profile has no budget block


def _get_tracker():
    """Lazy singleton: creates BudgetTracker once from the active profile.

    If the SQLite open fails, returns a :class:`FailedBudgetTracker`
    sentinel that reports ``exceeded`` — blocking cloud calls on this
    invocation.  The real tracker is retried on the next call.
    """
    global _budget_tracker_singleton, _budget_tracker_no_config
    if _budget_tracker_singleton is not None:
        return _budget_tracker_singleton
    if _budget_tracker_no_config:
        return None
    budget_config = None
    try:
        from core.local_tasks.profile import load_profile
        profile = load_profile()
        if profile.budget is None:
            _budget_tracker_no_config = True
            return None
        budget_config = profile.budget
        from core.budget import BudgetTracker
        from config import settings
        db_path = settings.base_dir / ".runtime" / "budget.db"
        db_path.parent.mkdir(parents=True, exist_ok=True)
        _budget_tracker_singleton = BudgetTracker(db_path, profile.budget)
        return _budget_tracker_singleton
    except Exception:
        import logging
        logging.getLogger(__name__).warning("BudgetTracker init failed; will retry", exc_info=True)
        if budget_config is not None:
            from core.budget import FailedBudgetTracker
            return FailedBudgetTracker(budget_config)
        return None


def _emit_task(task: str, **kwargs):
    from core.local_tasks import router
    envelope = router.run_task(task, sender="cli", budget_tracker=_get_tracker(), **kwargs)
    click.echo(json.dumps(envelope, ensure_ascii=False, indent=2))
    raise SystemExit(_TASK_EXIT.get(envelope.get("status"), 1))


_ESTADO_ORCAMENTO = {"normal": "normal", "warning": "atenção", "critical": "crítico", "exceeded": "esgotado"}


@cli.command("budget")
@click.option("--history", "history_days", type=click.IntRange(1, 365), default=None, help="Mostra gasto por dia, últimos N dias")
@click.option("--rebuild", "do_rebuild", is_flag=True, help="Reconstrói budget.db a partir dos eventos")
def budget_cmd(history_days, do_rebuild):
    """Orçamento de chamadas pagas: gasto, limite, estado."""
    from core.local_tasks.profile import load_profile
    try:
        profile = load_profile()
    except Exception as exc:
        click.echo(f"Erro ao carregar o perfil: {exc}")
        raise SystemExit(1)
    if profile.budget is None:
        click.echo("Orçamento não configurado no perfil.")
        raise SystemExit(0)
    from core.budget import BudgetTracker
    from config import settings
    db_path = settings.base_dir / ".runtime" / "budget.db"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        tracker = BudgetTracker(db_path, profile.budget)
        if do_rebuild:
            _rebuild_budget(tracker, settings.base_dir)
            return
        if history_days is not None:
            for row in tracker.history(history_days):
                click.echo(f"  {row['date']}  US$ {row['actual_usd']:.4f}")
            return
        st = tracker.status()
    except sqlite3.Error:
        click.echo(f"Não foi possível ler o banco de orçamento em {db_path}.")
        click.echo("Apague esse arquivo e rode 'cli.py budget --rebuild': o gasto das tarefas volta do log de eventos.")
        click.echo("O gasto do ask não fica no log e se perde: o período recomeça sem ele.")
        raise SystemExit(1)
    click.echo(f"Orçamento: {_ESTADO_ORCAMENTO.get(st.state, st.state)}")
    for rotulo, gasto, limite, saldo in (("Dia", st.daily_spent, st.daily_limit, st.daily_remaining),
                                         ("Mês", st.monthly_spent, st.monthly_limit, st.monthly_remaining)):
        pct = (gasto / limite * 100) if limite > 0 else 0
        click.echo(f"{rotulo}: US$ {gasto:.2f} de {limite:.2f} ({pct:.0f}%), saldo US$ {saldo:.2f}")


def _cost_number(value):
    """Valor de custo do evento para o rebuild: ausente ou ``null`` vale 0.0 (como o antigo
    ``or 0.0``); número finito que não seja bool vira ``float``; qualquer outro valor (texto,
    bool, NaN, inf) devolve ``None`` e a linha é pulada."""
    if value is None:
        return 0.0
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    value = float(value)
    return value if math.isfinite(value) else None


def _rebuild_budget(tracker, base_dir):
    """Rebuild budget.db from all available events files."""
    from core.budget import _to_utc_iso
    events_log = base_dir / ".runtime" / "events.jsonl"
    # Read all rotated + current event files (oldest to newest)
    sources = []
    for i in range(3, 0, -1):
        rotated = events_log.with_name(f"{events_log.stem}.{i}{events_log.suffix}")
        if rotated.exists():
            sources.append(rotated)
    if events_log.exists():
        sources.append(events_log)
    # Phase 1: populate staging table (outside exclusive transaction)
    tracker.create_staging_table()
    count = 0
    ignored = 0  # linhas com JSON inválido, sem envelope_id ou sem ts válido: puladas
    totals = {}  # envelope_id -> actual_usd (o primeiro vence, como o INSERT OR IGNORE)
    for source_path in sources:
        try:
            text = source_path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        for line in text.split("\n"):
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except ValueError:
                ignored += 1
                continue
            if not isinstance(record, dict):
                ignored += 1
                continue
            if record.get("kind") != "task.result":
                continue
            cost = record.get("cost")
            if cost is None:
                continue
            envelope_id = record.get("id")
            ts = record.get("ts")
            if not isinstance(cost, dict) or not envelope_id or not isinstance(ts, str):
                ignored += 1
                continue
            try:
                _to_utc_iso(ts)
            except ValueError:
                ignored += 1
                continue
            actual_usd = _cost_number(cost.get("actual_usd"))
            paid_equivalent_usd = _cost_number(cost.get("paid_equivalent_usd"))
            if actual_usd is None or paid_equivalent_usd is None:
                ignored += 1
                continue
            tracker.insert_staging(
                envelope_id=envelope_id,
                ts=ts,
                trace_id=record.get("trace_id"),
                task=record.get("task"),
                sender=record.get("from"),
                provider=cost.get("provider"),
                model=cost.get("model"),
                tier=cost.get("tier"),
                tokens_in=cost.get("tokens_in", 0),
                tokens_out=cost.get("tokens_out", 0),
                actual_usd=actual_usd,
                paid_equivalent_usd=paid_equivalent_usd,
            )
            if envelope_id not in totals:
                totals[envelope_id] = actual_usd
                count += 1
    tracker.commit_staging()
    # Phase 2: reconcile and swap (exclusive transaction)
    tracker.rebuild_reconcile()
    click.echo("\u26a0 A reconstru\u00e7\u00e3o cobre apenas o hist\u00f3rico "
               "dispon\u00edvel nos arquivos de eventos.")
    # Final report: soma do actual_usd dos registros reconstru\u00eddos (todos os per\u00edodos).
    total_usd = sum(totals.values())
    click.echo(f"Reconstru\u00eddo: {count} registros, ignoradas: {ignored}, "
               f"US$ {total_usd:.4f} acumulado.")


@cli.group()
def task():
    """Tarefas pequenas executadas pelo modelo local."""


@task.command("classify")
@click.argument("text", required=False)
@click.option("--file", "file_path", type=click.Path(exists=True, dir_okay=False), default=None, help="Lê o texto de um arquivo UTF-8")
def task_classify(text, file_path):
    _emit_task("classify", text=_task_text(text, file_path))


@task.command("extract")
@click.option("--template", required=True, help="Template, ex.: adr@1")
@click.argument("text", required=False)
@click.option("--file", "file_path", type=click.Path(exists=True, dir_okay=False), default=None, help="Lê o texto de um arquivo UTF-8")
def task_extract(template, text, file_path):
    _emit_task("extract", text=_task_text(text, file_path), template=template)


@task.command("summarize")
@click.option("--words", "words", type=int, default=120, show_default=True, help="Tamanho alvo do resumo, em palavras")
@click.argument("text", required=False)
@click.option("--file", "file_path", type=click.Path(exists=True, dir_okay=False), default=None, help="Lê o texto de um arquivo UTF-8")
def task_summarize(words, text, file_path):
    _emit_task("summarize", text=_task_text(text, file_path), target_words=words)


@task.command("validate")
@click.option("--template", required=True, help="Template, ex.: adr@1")
@click.option("--source", "source_path", type=click.Path(exists=True, dir_okay=False), default=None, help="Fonte para conferência pelo modelo")
@click.argument("text", required=False)
@click.option("--file", "file_path", type=click.Path(exists=True, dir_okay=False), default=None, help="Lê o documento de um arquivo UTF-8")
def task_validate(template, source_path, text, file_path):
    document = _task_text(text, file_path)
    source = _read_text_file(source_path) if source_path else None
    _emit_task("validate", text=document, template=template, source=source)


@task.command("status")
def task_status():
    """Estado do runtime local (mesmo de local_tasks_status).

    event_write_failures é contado por processo: aqui vale só para este comando;
    as falhas do servidor MCP aparecem em local_tasks_status.
    """
    from core.local_tasks import router
    click.echo(json.dumps(router.status(), ensure_ascii=False, indent=2))


def _case_passed(case: dict, envelope: dict) -> bool:
    if envelope.get("status") != "ok":
        return False
    payload = envelope.get("payload") or {}
    expect = case.get("expect") or {}
    if "labels" in expect:
        labels = payload.get("labels") or {}
        if any(labels.get(k) != v for k, v in expect["labels"].items()):
            return False
    if "required_keys" in expect and any(k not in payload for k in expect["required_keys"]):
        return False
    if "min_points" in expect and len(payload.get("key_points") or []) < expect["min_points"]:
        return False
    if "valid" in expect and payload.get("valid") != expect["valid"]:
        return False
    return True


def _no_provider_message(info: dict) -> str:
    """Mensagem de saída do task-eval quando nenhum provedor do perfil pode responder."""
    providers = info.get("providers") or []
    if not providers:
        return (f"Nenhum provedor disponível: Ollama indisponível ({info['local_model']}). "
                "Inicie o Ollama e baixe o modelo antes de avaliar.")
    parts = []
    for p in providers:
        state = "sem chave" if not p["configured"] else ("ok" if p["available"] else "indisponível")
        parts.append(f"{p['name']} ({p['model']}): {state}")
    return ("Nenhum provedor disponível no perfil " + str(info.get("profile")) + ": "
            + "; ".join(parts) + ". Defina a chave no arquivo de ambiente ou inicie o Ollama antes de avaliar.")


@cli.command("task-eval")
@click.option("--min-accuracy", type=float, default=0.6, show_default=True, help="Acerto geral mínimo; abaixo disso sai com 1")
@click.option("--profile", "profile_name", default=None, help="Nome do perfil (padrão: perfil ativo)")
def task_eval(min_accuracy, profile_name):
    """Avalia as tarefas locais contra tests/golden_dataset_local_tasks.json."""
    from core.local_tasks import router
    eval_tracker = None
    try:
        profile = router.load_profile(profile_name)
        client = router.build_client(profile)
        info = router.status(profile)  # sondagem curta
        if profile.budget is not None:
            from core.budget import BudgetTracker
            db_path = settings.base_dir / ".runtime" / "budget.db"
            db_path.parent.mkdir(parents=True, exist_ok=True)
            eval_tracker = BudgetTracker(db_path, profile.budget)
    except Exception as exc:
        click.echo(f"Erro ao preparar a avaliação: {exc}")
        raise SystemExit(1)
    if not info["model_available"]:
        click.echo(_no_provider_message(info))
        raise SystemExit(1)
    cases = json.loads(_GOLDEN_LOCAL_TASKS.read_text(encoding="utf-8"))
    stats: dict = {}
    for case in cases:
        envelope = router.run_task(
            case["task"], text=case["text"], template=case.get("template"),
            target_words=case.get("target_words", 120), source=case.get("source"),
            sender="task-eval", profile=profile, client=client,
            budget_tracker=eval_tracker,
        )
        row = stats.setdefault(case["task"], {"cases": 0, "passed": 0, "escalate": 0,
                                                "ms_total": 0, "tiers": {}})
        row["cases"] += 1
        row["passed"] += int(_case_passed(case, envelope))
        row["escalate"] += int(envelope.get("status") == "escalate")
        cost = envelope.get("cost") or {}
        row["ms_total"] += cost.get("ms", 0)
        tier = cost.get("tier", "unknown")
        row["tiers"][tier] = row["tiers"].get(tier, 0) + 1
    for name, row in stats.items():
        avg_ms = row["ms_total"] / row["cases"] if row["cases"] else 0
        tiers_str = " ".join(f"{t}={c}" for t, c in sorted(row["tiers"].items()))
        click.echo(f"{name}: casos={row['cases']} acertos={row['passed']} escalate={row['escalate']} "
                   f"acerto={row['passed'] / row['cases']:.0%} latência_média_ms={avg_ms:.0f} {tiers_str}")
    total = sum(r["cases"] for r in stats.values())
    accuracy = sum(r["passed"] for r in stats.values()) / total if total else 0.0
    click.echo(f"Acerto geral: {accuracy:.0%} (mínimo {min_accuracy:.0%})")
    if accuracy < min_accuracy:
        raise SystemExit(1)


# ── Demandas ────────────────────────────────────────────────────────

def _id_demanda(valor: str) -> str:
    return valor.strip().upper()


def _servico_demandas():
    """(serviço, catálogo de produtos) com o banco de `settings.demands_db` e o catálogo do perfil ativo."""
    from core import demand_lifecycle
    from core.geracao import ligacao
    from core.produtos import ProdutosInvalidos, ler_produtos
    caminho = settings.demands_db
    try:
        svc = demand_lifecycle.DemandLifecycleService(caminho)
    except (sqlite3.Error, OSError):
        click.echo(f"Não foi possível ler o banco de demandas em {caminho}.")
        raise SystemExit(1)
    try:
        catalogo = ligacao.caminho_produtos()
    except LookupError as exc:
        click.echo(f"Perfil {exc} não encontrado (variável BRAIN_PROFILE).")
        raise SystemExit(1)
    if not catalogo.parent.is_dir():
        click.echo(f"Perfil {catalogo.parent.name} não encontrado em {catalogo.parent.parent} (variável BRAIN_PROFILE).")
        raise SystemExit(1)
    try:
        produtos = ler_produtos(catalogo)
    except ProdutosInvalidos as exc:
        click.echo(f"Catálogo de produtos inválido: {exc}")
        raise SystemExit(1)
    if not produtos:
        click.echo(f"Aviso: perfil sem catálogo de produtos ({catalogo}); o produto da triagem não é conferido "
                   "contra um catálogo.", err=True)
    svc.set_produtos(list(produtos) or None)
    return svc, produtos


def _erros_de_demanda(funcao):
    """Erros esperados dos comandos de demanda viram mensagem e saída 1, sem traceback."""
    import functools

    @functools.wraps(funcao)
    def embrulho(*args, **kwargs):
        from core.demand_lifecycle import DemandNotFoundError
        from core.docs_registry import DocsRegistryError
        try:
            return funcao(*args, **kwargs)
        except DemandNotFoundError as exc:
            achado = re.search(r"DEM-\d+", str(exc))
            click.echo(f"Demanda {achado.group(0) if achado else '?'} não encontrada.")
        except DocsRegistryError as exc:
            click.echo(str(exc))
        except (sqlite3.Error, OSError):
            click.echo(f"Não foi possível ler o banco de demandas em {settings.demands_db}.")
        raise SystemExit(1)
    return embrulho


def _demanda_ou_sai(svc, demanda_id: str):
    demanda = svc.get_demand(demanda_id)
    if demanda is None:
        click.echo(f"Demanda {demanda_id} não encontrada.")
        raise SystemExit(1)
    return demanda


def _ficha_do_produto_ou_sai(produto) -> None:
    """Com os rascunhos gravados na pasta de fichas, o produto tem de ser uma ficha existente."""
    from core.docs_registry import docs_root
    from core.produtos import SLUG_PRODUTO_RE
    raiz = docs_root()
    if raiz.resolve() != Path(settings.fichas_dir).resolve():
        return
    if not isinstance(produto, str) or not SLUG_PRODUTO_RE.match(produto):
        click.echo(f"Triagem com produto inválido: {produto!r}.")
        raise SystemExit(1)
    if not (raiz / produto / "ficha.md").is_file():
        click.echo(f"Produto {produto} não tem ficha em {raiz / produto}. Crie com 'cli.py ficha nova'.")
        raise SystemExit(1)


def _pendencia_legivel(item: str) -> str:
    partes = item.split(":")
    if item == "triagem":
        return "triagem aprovada"
    if item == "visao:aprovada_por":
        return "registrar quem aprovou a visão ('cli.py demanda aprovar-visao')"
    if item == "docs_repo":
        return "a pasta de documentos, ou uma página dela, não pôde ser lida"
    if len(partes) >= 3 and partes[-1] == "proposta":
        return f"{partes[0]}: a página {':'.join(partes[1:-1])} ainda está em proposta"
    if partes[0] == "regras" and len(partes) >= 2:
        return f"regra ausente ou não aprovada: {':'.join(partes[1:])}"
    if len(partes) >= 2:
        return f"{partes[0]}: a página {':'.join(partes[1:])} não existe"
    return f"artefato {item}"


def _estado_da_triagem(triagem) -> str:
    if not isinstance(triagem, dict) or not triagem:
        return "ausente"
    por = str(triagem.get("aprovada_por") or "").strip()
    return f"aprovada por {por}" if por else "pendente de aprovação"


def _erros_da_triagem(triagem: dict, produtos) -> list:
    from core.triagem import erros_triagem
    return erros_triagem(triagem, list(produtos) if produtos else None)


def _json_ou_sai(texto: str, oque: str):
    try:
        return json.loads(texto)
    except ValueError as exc:
        click.echo(f"{oque}: não é JSON válido ({exc}).")
        raise SystemExit(1)


@cli.group("demanda")
def demanda_grupo():
    """Demandas: criar, triar e conduzir pelas fases. Quem aprova é sempre um papel (ex.: gestor-demandas)."""


@demanda_grupo.command("nova")
@click.argument("titulo")
@click.option("--descricao", default="", help="Texto do pedido")
@click.option("--prioridade", default="medium", show_default=True)
@click.option("--projeto", default=None, help="Slug da ficha da demanda até a triagem dizer o produto (ADR-009)")
@_erros_de_demanda
def demanda_nova(titulo, descricao, prioridade, projeto):
    """Cria uma demanda na fase intake."""
    if projeto is not None and not (re.match(r"^[a-z0-9][a-z0-9-]*$", projeto)
                                    and (settings.fichas_dir / projeto / "ficha.md").is_file()):
        click.echo(f"Projeto {projeto} não tem ficha em {settings.fichas_dir}.")
        raise SystemExit(1)
    svc, _ = _servico_demandas()
    demanda = svc.create_demand(titulo, descricao, source="cli", priority=prioridade)
    if projeto:
        svc.update_classification(demanda.id, {"projeto": projeto})
    click.echo(f"Demanda {demanda.id} criada em intake.")


@demanda_grupo.command("listar")
@click.option("--fase", default=None, help="Só as demandas nesta fase")
@_erros_de_demanda
def demanda_listar(fase):
    """Lista as demandas: id, fase, trilha, produto e título."""
    from core.demand_lifecycle import Phase
    svc, _ = _servico_demandas()
    try:
        filtro = Phase(fase) if fase else None
    except ValueError:
        click.echo(f"Fase desconhecida: {fase}. Use uma de: {', '.join(p.value for p in Phase)}.")
        raise SystemExit(1)
    demandas = svc.list_demands(phase=filtro, limit=500)
    if not demandas:
        click.echo("Nenhuma demanda.")
        return
    for d in demandas:
        triagem = (d.artefacts or {}).get("triagem")
        triagem = triagem if isinstance(triagem, dict) else {}
        click.echo(f"{d.id}  {d.phase.value}  {triagem.get('trilha') or '-'}  {triagem.get('produto') or '-'}  {d.title}")


@demanda_grupo.command("mostrar")
@click.argument("demanda")
@_erros_de_demanda
def demanda_mostrar(demanda):
    """Mostra fase, triagem, artefatos e o que falta para sair da fase."""
    svc, _ = _servico_demandas()
    d = _demanda_ou_sai(svc, _id_demanda(demanda))
    artefatos = d.artefacts or {}
    triagem = artefatos.get("triagem") if isinstance(artefatos.get("triagem"), dict) else {}
    click.echo(f"{d.id}: {d.title}")
    click.echo(f"Fase: {d.phase.value}")
    click.echo(f"Trilha: {triagem.get('trilha') or '-'}")
    click.echo(f"Produto: {triagem.get('produto') or '-'}")
    click.echo(f"Triagem: {_estado_da_triagem(artefatos.get('triagem'))}")
    if triagem and not triagem.get("trilha") and triagem.get("trilha_sugerida"):
        click.echo(f"Trilha sugerida no rascunho: {triagem['trilha_sugerida']}")
    click.echo(f"Artefatos: {', '.join(sorted(artefatos)) or '-'}")
    pendencias = svc.pendencias(d.id)
    if pendencias:
        click.echo(f"Falta para sair de {d.phase.value}:")
        for item in pendencias:
            click.echo(f"  - {_pendencia_legivel(item)}")
    else:
        click.echo(f"Nada falta para sair de {d.phase.value}.")


@demanda_grupo.command("triar")
@click.argument("demanda")
@click.option("--arquivo", type=click.Path(dir_okay=False), default=None, help="JSON com a triagem inteira")
@click.option("--aprovar-por", "aprovar_por", default=None, help="Papel que aprova a triagem já gravada (ex.: gestor-demandas)")
@click.option("--trilha", type=click.Choice(["operacional", "correcao_direta", "leve", "completa"]), default=None,
              help="Trilha escolhida por quem aprova (obrigatória com --aprovar-por)")
@_erros_de_demanda
def demanda_triar(demanda, arquivo, aprovar_por, trilha):
    """Grava a triagem de um arquivo, ou aprova a que já está na demanda."""
    if (arquivo is None) == (aprovar_por is None):
        raise click.UsageError("informe exatamente um entre --arquivo e --aprovar-por")
    if aprovar_por is not None and (trilha is None or not aprovar_por.strip()):
        raise click.UsageError("--aprovar-por exige um papel e a --trilha escolhida")
    if arquivo is not None and trilha is not None:
        raise click.UsageError("--trilha só vale com --aprovar-por; no arquivo, a trilha vai no JSON")
    svc, produtos = _servico_demandas()
    d = _demanda_ou_sai(svc, _id_demanda(demanda))
    if arquivo is not None:
        try:
            triagem = json.loads(Path(arquivo).read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as exc:
            click.echo(f"Arquivo de triagem inválido: {exc}")
            raise SystemExit(1)
        if not isinstance(triagem, dict):
            click.echo("Arquivo de triagem inválido: esperado um objeto JSON.")
            raise SystemExit(1)
        aprovada = bool(str(triagem.get("aprovada_por") or "").strip())
        erros = _erros_da_triagem(triagem, produtos)
        if not aprovada:
            # pendente: a aprovação e a trilha ficam para quem aprova
            erros = [e for e in erros if "aprovada_por" not in e
                     and not (e.startswith("trilha ausente") and not triagem.get("trilha"))]
    else:
        atual = (d.artefacts or {}).get("triagem")
        if not isinstance(atual, dict) or not atual:
            click.echo(f"Demanda {d.id} não tem triagem para aprovar.")
            raise SystemExit(1)
        from datetime import datetime, timezone
        from core.triagem import aprovar_triagem
        triagem, erros = aprovar_triagem(atual, trilha, aprovar_por, datetime.now(timezone.utc),
                                         list(produtos) if produtos else None)
        aprovada = True
    if erros:
        click.echo("Triagem recusada:")
        for erro in erros:
            click.echo(f"  - {erro}")
        raise SystemExit(1)
    _ficha_do_produto_ou_sai(triagem.get("produto"))
    try:
        svc.update_artefact(d.id, "triagem", triagem)
    except ValueError as exc:
        click.echo(f"Triagem recusada: {exc}")
        raise SystemExit(1)
    from core.eventos import Eventos
    if arquivo is not None:
        Eventos(settings.demands_db).registrar(d.id, "artefato.entregue", "cli", {"artefato": "triagem"})
    else:
        Eventos(settings.demands_db).registrar(d.id, "confirmacao.respondida", "cli",
                                               {"tipo_confirmacao": "triagem", "resposta": "aprovada"})
    click.echo("Triagem gravada e aprovada." if aprovada else "Triagem gravada (pendente de aprovação).")


@demanda_grupo.command("trilha")
@click.argument("demanda")
@click.argument("nova", type=click.Choice(["operacional", "correcao_direta", "leve", "completa"]))
@click.option("--motivo", required=True, help="Por que a trilha muda")
@click.option("--ator", required=True, help="Papel que decide a troca")
@_erros_de_demanda
def demanda_trilha(demanda, nova, motivo, ator):
    """Troca a trilha de uma triagem já aprovada, registrando motivo e autor."""
    svc, _ = _servico_demandas()
    d = _demanda_ou_sai(svc, _id_demanda(demanda))
    triagem = (d.artefacts or {}).get("triagem")
    if not isinstance(triagem, dict) or not str(triagem.get("aprovada_por") or "").strip():
        click.echo(f"Demanda {d.id} não tem triagem aprovada. A primeira trilha é escolhida em 'cli.py demanda triar'.")
        raise SystemExit(1)
    try:
        svc.rebaixar_trilha(d.id, nova, motivo, ator)
    except ValueError as exc:
        click.echo(f"Trilha não trocada: {exc}")
        raise SystemExit(1)
    click.echo(f"Demanda {d.id}: trilha {nova}.")


@demanda_grupo.command("aprovar-visao")
@click.argument("demanda")
@click.option("--por", required=True, help="Papel que aprovou a visão")
@_erros_de_demanda
def demanda_aprovar_visao(demanda, por):
    """Registra quem aprovou a visão, preservando a página vinculada."""
    svc, _ = _servico_demandas()
    d = _demanda_ou_sai(svc, _id_demanda(demanda))
    visao = (d.artefacts or {}).get("visao")
    atual = visao if isinstance(visao, dict) else ({"pagina": visao} if isinstance(visao, str) and visao.strip() else {})
    if not str(atual.get("pagina") or "").strip():
        click.echo(f"Demanda {d.id} não tem visão gerada.")
        raise SystemExit(1)
    svc.update_artefact(d.id, "visao", {**atual, "aprovada_por": por.strip()})
    click.echo(f"Demanda {d.id}: visão aprovada por {por.strip()}.")


@demanda_grupo.command("artefato")
@click.argument("demanda")
@click.argument("nome")
@click.option("--valor", default=None, help="Valor em JSON (texto entre aspas, objeto ou lista)")
@click.option("--arquivo", type=click.Path(dir_okay=False), default=None, help="Arquivo JSON com o valor")
@_erros_de_demanda
def demanda_artefato(demanda, nome, valor, arquivo):
    """Grava um artefato que não é gerado: evidence, teste_reproducao, aceite_area, ou rastreio
    (o caminho de um arquivo JSON de rastreio)."""
    if (valor is None) == (arquivo is None):
        raise click.UsageError("informe exatamente um entre --valor e --arquivo")
    if nome == "triagem":
        click.echo("A triagem é gravada por 'cli.py demanda triar'.")
        raise SystemExit(1)
    if nome == "geracao":
        click.echo("O registro de geração é mantido por 'cli.py gerar-artefatos'.")
        raise SystemExit(1)
    svc, _ = _servico_demandas()
    d = _demanda_ou_sai(svc, _id_demanda(demanda))
    if arquivo is not None:
        try:
            valor = Path(arquivo).read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError) as exc:
            click.echo(f"Arquivo ilegível: {exc}")
            raise SystemExit(1)
    conteudo = _json_ou_sai(valor, "Valor do artefato")
    svc.update_artefact(d.id, nome, conteudo)
    click.echo(f"Demanda {d.id}: artefato {nome} gravado.")


@demanda_grupo.command("avancar")
@click.argument("demanda")
@click.option("--ator", required=True, help="Papel que conduz a demanda")
@click.option("--motivo", default="", help="Justificativa da mudança de fase")
@_erros_de_demanda
def demanda_avancar(demanda, ator, motivo):
    """Tenta levar a demanda à próxima fase; se o portão recusar, lista o que falta."""
    from core.demand_lifecycle import InvalidTransitionError, MissingArtefactError, Phase
    from core.triagem import PROXIMA_FASE
    svc, _ = _servico_demandas()
    d = _demanda_ou_sai(svc, _id_demanda(demanda))
    origem = d.phase.value
    destino = PROXIMA_FASE.get(origem)
    if destino is None:
        click.echo(f"Demanda {d.id} está em {origem}, que não tem próxima fase.")
        raise SystemExit(1)
    try:
        svc.transition(d.id, Phase(destino), actor=ator, reason=motivo)
    except MissingArtefactError as exc:
        click.echo("Não avançou. Falta:")
        for item in exc.missing:
            click.echo(f"  - {_pendencia_legivel(item)}")
        if exc.detail:
            click.echo(f"Detalhe: {exc.detail}")
        raise SystemExit(1)
    except InvalidTransitionError as exc:
        click.echo(f"Não avançou: {exc}")
        raise SystemExit(1)
    click.echo(f"Demanda {d.id}: {origem} → {destino}.")


@cli.command("gerar-artefatos")
@click.argument("demanda")
@click.option("--refazer", is_flag=True,
              help="Apaga e regera as páginas ainda em proposta, inclusive as editadas à mão; "
                   "páginas validadas ou aprovadas nunca são tocadas")
@_erros_de_demanda
def gerar_artefatos_cmd(demanda, refazer):
    """Gera os rascunhos dos artefatos da fase atual da DEMANDA; sai com 1 se algum falhar."""
    from core.geracao import ligacao
    svc, _ = _servico_demandas()
    d = _demanda_ou_sai(svc, _id_demanda(demanda))
    triagem = (d.artefacts or {}).get("triagem")
    if isinstance(triagem, dict) and str(triagem.get("aprovada_por") or "").strip():
        _ficha_do_produto_ou_sai(triagem.get("produto"))
    try:
        resultados = ligacao.montar_gerador(svc, ligacao.caminho_produtos()).executar(d.id, refazer=refazer)
    except ValueError as exc:
        click.echo(f"Geração recusada: {exc}")
        raise SystemExit(1)
    if not resultados:
        click.echo("Nada a gerar nesta fase.")
        return
    falhou = False
    for artefato, reg in resultados.items():
        estado = reg.get("estado", "")
        caminho = reg.get("caminho")
        if isinstance(caminho, list):
            caminho = ", ".join(str(c) for c in caminho)
        detalhe = reg.get("motivo") if estado == "falhou" else (caminho or reg.get("motivo"))
        click.echo(f"{artefato}: {estado}" + (f" {detalhe}" if detalhe else ""))
        falhou = falhou or estado == "falhou"
    if falhou:
        raise SystemExit(1)


_ARTEFATO_EVAL = Path(__file__).resolve().parent / "tests" / "fixtures" / "artefato_eval.json"
_ARTEFATO_TEMPLATES = ("triagem@1", "visao@1", "cronograma@1", "regras@1",
                       "historias@1", "casos-de-uso@1", "rnf@1", "telas@1")


@cli.command("artefato-eval")
@click.option("--dataset", "dataset_path", type=click.Path(exists=True, dir_okay=False, path_type=Path),
              default=None, help="JSON com demandas (titulo, descricao); padrão: tests/fixtures/artefato_eval.json")
@click.option("--min-valid", type=float, default=0.6, show_default=True, help="Fração mínima de rascunhos válidos; abaixo disso sai com 1")
def artefato_eval_cmd(dataset_path, min_valid):
    """Mede se o modelo da cadeia gera rascunhos válidos nos 8 templates (chamadas reais e pagas)."""
    from core.geracao import ligacao
    from core.protocol import registry
    try:
        demandas = json.loads((dataset_path or _ARTEFATO_EVAL).read_text(encoding="utf-8"))
        if not isinstance(demandas, list) or not demandas or not all(
                isinstance(d, dict) and isinstance(d.get("titulo"), str) and isinstance(d.get("descricao"), str)
                for d in demandas):
            raise ValueError("esperada uma lista não vazia de objetos com titulo e descricao")
    except (OSError, ValueError) as exc:
        click.echo(f"Conjunto de demandas inválido: {exc}")
        raise SystemExit(1)
    total = validos = 0
    custo_total = 0.0
    for demanda in demandas:
        texto = f"{demanda['titulo']}\n\n{demanda['descricao']}"
        for template in _ARTEFATO_TEMPLATES:
            ok, custo = False, 0.0
            try:
                env = ligacao._cliente_ia(template, texto)
                env = env if isinstance(env, dict) else {}
                cost = env.get("cost") if isinstance(env.get("cost"), dict) else {}
                custo = float(cost.get("actual_usd") or 0.0)
                payload = env.get("payload")
                ok = env.get("status") == "ok" and isinstance(payload, dict) and not registry.validate(template, payload)
            except Exception:
                ok = False
            total += 1
            validos += int(ok)
            custo_total += custo
            click.echo(f"{template} | {'válido' if ok else 'inválido'} | {custo:.4f}")
    fracao = validos / total if total else 0.0
    click.echo(f"Válidos: {validos}/{total} ({fracao:.0%}, mínimo {min_valid:.0%}) | custo_usd total {custo_total:.4f}")
    if fracao < min_valid:
        raise SystemExit(1)


@cli.command("despachante")
@click.option("--uma-vez", is_flag=True, help="Trata os eventos pendentes e sai")
@click.option("--intervalo", default=2, show_default=True, type=click.IntRange(1, 3600),
              help="Segundos entre ciclos (a resposta da ponte sai por aqui)")
def despachante_cmd(uma_vez, intervalo):
    """Pede ao mantenedor, pelo Telegram, a confirmação das triagens que chegam pendentes (ADR-007)."""
    import time
    from datetime import datetime, timezone
    from core import avisos, despachante, merge_lote, pulsos
    from core.confirmacoes import Confirmacoes
    from core.eventos import Eventos
    link_base = os.environ.get("HUGGSOS_LINK_BASE", "").strip()
    if not link_base.startswith("https://"):
        click.echo("Defina HUGGSOS_LINK_BASE com o endereço https do painel.")
        raise SystemExit(1)
    svc, _ = _servico_demandas()
    eventos, confirmacoes = Eventos(settings.demands_db), Confirmacoes(settings.demands_db)
    while True:
        try:
            n = despachante.processar(svc, eventos, confirmacoes, avisos.enviar, link_base, datetime.now(timezone.utc),
                                      relatar=lambda m: click.echo(f"despachante: {m}", err=True))
            if n:
                click.echo(f"despachante: {n} evento(s) tratado(s)")
            if merge_lote.ligado() and merge_lote.pendentes(settings.demands_db, datetime.now(timezone.utc)):
                for dem, estado in _aplicar_lote(lambda m: click.echo(f"despachante: {m}", err=True)).items():
                    click.echo(f"despachante: lote {dem}: {estado}")
        except Exception as exc:  # um ciclo ruim não derruba o serviço; o systemd guarda o log
            if pulsos.bloqueio(exc):
                pulsos.registrar_trava(settings.demands_db, "despachante", datetime.now(timezone.utc), lenta=False)
            click.echo(f"despachante: ciclo falhou ({type(exc).__name__}: {exc})", err=True)
        pulsos.bater(settings.demands_db, "despachante", datetime.now(timezone.utc))
        if uma_vez:
            return
        time.sleep(intervalo)


@cli.group("confirmacao")
def confirmacao_grupo():
    """Pedidos de ok ao mantenedor, entregues pelo despachante no Telegram com botão de link."""


@confirmacao_grupo.command("pedir")
@click.argument("descricao")
@click.option("--demanda", default="", help="Demanda a que o pedido se refere")
@click.option("--esperar", default=0, type=click.IntRange(0, 172800), help="Segundos esperando a resposta (0: não espera)")
def confirmacao_pedir(descricao, demanda, esperar):
    """Grava o pedido e a intenção do aviso. Com --esperar: sai 0 aprovada, 1 recusada, 2 sem resposta."""
    import time
    from datetime import datetime, timezone
    from core.confirmacoes import Confirmacoes
    from core.nucleo import banco, outbox
    agora = datetime.now(timezone.utc)
    cf = Confirmacoes(settings.demands_db)
    c = banco.conectar(settings.demands_db)
    try:
        with c:
            c.execute("BEGIN IMMEDIATE")
            aid = Confirmacoes.pedir_acao(c, descricao, agora, demanda=demanda, efeito="cli")
            outbox.enfileirar(c, outbox.AVISO, f"aprovacao:{aid}", "no_maximo_uma",
                              {"aprovacao_id": aid, "modelo": "acao", "demanda": demanda or f"PED-{aid}",
                               "titulo": descricao[:200], "trilha": ""}, agora)
    finally:
        c.close()
    click.echo(f"pedido {aid} gravado; o despachante manda o aviso")
    fim = time.monotonic() + esperar
    while esperar:
        resposta, _ = cf.situacao(aid)
        if resposta:
            click.echo(f"pedido {aid}: {resposta}")
            raise SystemExit(0 if resposta == "aprovada" else 1)
        if time.monotonic() >= fim:
            click.echo(f"pedido {aid}: sem resposta em {esperar}s")
            raise SystemExit(2)
        time.sleep(min(5, max(0.1, fim - time.monotonic())))


@cli.group("agente")
def agente_grupo():
    """Agente pessoal ReAct: pede, roda e retoma execuções (Fase 5)."""


@agente_grupo.command("pedir")
@click.argument("objetivo")
@click.option("--demanda", default="", help="Demanda a que a execução se refere")
def agente_pedir(objetivo, demanda):
    """Põe um objetivo na fila do agente; `agente rodar` o executa."""
    from datetime import datetime, timezone
    from core.agente import servico
    eid = servico.pedir(settings.demands_db, objetivo, datetime.now(timezone.utc), demanda=demanda)
    click.echo(f"execução {eid} na fila")


@agente_grupo.command("rodar")
@click.option("--uma-vez", is_flag=True, help="Roda o que estiver na fila e sai")
@click.option("--intervalo", default=20, show_default=True, type=click.IntRange(1, 3600))
def agente_rodar(uma_vez, intervalo):
    """Toma execuções do agente (novas ou aprovadas) e roda até concluir ou parar para o ok do mantenedor."""
    import socket
    import time
    from datetime import datetime, timezone
    from core import pulsos
    from core.agente import servico
    from core.agente.react import Agente
    from core.geracao.ligacao import _busca
    from core.local_tasks.answer import default_budget_tracker
    from core.local_tasks.profile import load_profile
    from core.local_tasks.providers import build_client
    perfil = load_profile()
    cliente, tracker = build_client(perfil), default_budget_tracker(perfil)
    modelo = perfil.providers[0].model if perfil.providers else perfil.local_model
    try:
        esquema = servico.esquema_do_perfil(perfil)
    except ValueError as exc:
        raise click.ClickException(str(exc)) from None
    ferramentas = servico.ferramentas_padrao(_busca)
    dono = f"{socket.gethostname()}:{os.getpid()}"
    while True:
        try:
            while (ex := servico.rodar_uma(settings.demands_db, dono, lambda obj: Agente(
                    obj, ferramentas, cliente, modelo, preco=lambda f: servico.preco_da_chamada(cliente, f),
                    esquema=esquema),
                    tracker)) is not None:
                click.echo(f"agente: execução {ex.id} {ex.estado.value}{' (' + ex.motivo + ')' if ex.motivo else ''}")
                pulsos.bater(settings.demands_db, "agente", datetime.now(timezone.utc))  # fila longa: vivo entre execuções
        except Exception as exc:  # uma execução ruim não derruba o executor
            if pulsos.bloqueio(exc):
                pulsos.registrar_trava(settings.demands_db, "agente", datetime.now(timezone.utc), lenta=False)
            click.echo(f"agente: ciclo falhou ({type(exc).__name__}: {exc})", err=True)
        pulsos.bater(settings.demands_db, "agente", datetime.now(timezone.utc))
        if uma_vez:
            return
        time.sleep(intervalo)


@cli.command("ponte")
@click.option("--relay", default="/run/huggsos-openbot/relay.sock", show_default=True, help="Socket do relay do OpenBot")
@click.option("--uma-vez", is_flag=True, help="Uma volta só, sem esperar mensagem nova")
def ponte_cmd(relay, uma_vez):
    """O que o mantenedor escreve ao bot vai ao agente do OpenBot, e a resposta volta pelo Telegram, sem pedir ok."""
    import time
    from datetime import datetime, timezone
    from core import coletores, ponte, pulsos
    from core.avisos import AvisoFalhou
    ponte.iniciar(settings.demands_db, datetime.now(timezone.utc))
    cliente_relay = ponte.RelaySocket(relay)
    while True:
        try:
            try:
                espera = 0 if uma_vez else ponte.espera_do_telegram(settings.demands_db)
                coletores.coletar_telegram(settings.demands_db, datetime.now(timezone.utc), espera=espera)
            except AvisoFalhou as exc:
                click.echo(f"ponte: Telegram ({exc})", err=True)
                if not uma_vez:
                    time.sleep(10)
            for id_externo, estado in ponte.processar(settings.demands_db, cliente_relay,
                                                      datetime.now(timezone.utc)).items():
                click.echo(f"ponte: {id_externo} {estado}")
        except sqlite3.OperationalError as exc:
            if not pulsos.bloqueio(exc):
                raise
            # banco travado é passageiro: conta e tenta na próxima volta, em vez de derrubar a ponte
            pulsos.registrar_trava(settings.demands_db, "ponte", datetime.now(timezone.utc), lenta=False)
            click.echo(f"ponte: banco travado ({exc})", err=True)
        pulsos.bater(settings.demands_db, "ponte", datetime.now(timezone.utc))
        if uma_vez:
            return


@cli.group("politica")
def politica_grupo():
    """Política de autonomia (ADR-008): aprova sozinha a triagem de baixo risco; o resto vai ao mantenedor."""


@politica_grupo.command("avaliar")
@click.option("--demanda", default=None, help="Só esta demanda (DEM-NNN)")
@click.option("--aplicar", is_flag=True, help="Grava a decisão e move para spike a demanda aprovada")
def politica_avaliar(demanda, aplicar):
    """Decisão da política para cada demanda em intake com triagem."""
    from datetime import datetime, timezone
    from core import pausa, politica
    from core.agente import servico
    from core.demand_lifecycle import Phase
    from core.local_tasks.answer import default_budget_tracker
    from core.local_tasks.profile import load_profile
    svc, _ = _servico_demandas()
    perfil = load_profile()
    tracker = default_budget_tracker(perfil) if perfil.budget is not None else None
    # sem orçamento no perfil, o disponível é 0 e nada passa sozinho
    estimativa = perfil.budget.por_demanda_usd if perfil.budget is not None else 0.0
    if demanda:
        alvo = _demanda_ou_sai(svc, _id_demanda(demanda))
        demandas = [alvo] if alvo.phase == Phase.INTAKE else []
    else:
        demandas = svc.list_demands(Phase.INTAKE, limit=1000)
    for d in demandas:
        if not (d.artefacts or {}).get("triagem"):
            continue
        agora = datetime.now(timezone.utc)
        disp = servico.disponivel(settings.demands_db, tracker, agora, demanda=d.id) if tracker else 0.0
        if aplicar:
            decisao = politica.aplicar(svc, settings.demands_db, d.id, agora, disponivel_usd=disp,
                                       estimativa_usd=estimativa)
        else:
            decisao = politica.avaliar(d, em_andamento=politica.em_andamento(svc), disponivel_usd=disp,
                                       estimativa_usd=estimativa, pausado=pausa.pausado(settings.demands_db))
        click.echo(f"{d.id}: {'aprova' if decisao.aprova else 'vai ao mantenedor'}")
        for motivo in decisao.motivos:
            click.echo(f"  - {motivo}")


@cli.command("vigia")
@click.option("--estado", "so_estado", is_flag=True, help="Mostra os pulsos e as travas de hoje, sem enviar nada")
def vigia_cmd(so_estado):
    """Avisa pelo Telegram o serviço que parou de bater o pulso, e quando ele volta (timer de 5 min)."""
    from datetime import datetime, timezone
    from core import avisos, pulsos
    from core.nucleo import banco
    agora = datetime.now(timezone.utc)
    banco.preparar(settings.demands_db)
    if so_estado:
        ultimos, atrasados = pulsos.ultimos(settings.demands_db), pulsos.atrasados(settings.demands_db, agora)
        for servico in pulsos.ESPERADOS:
            if servico not in ultimos:
                click.echo(f"{servico}: sem pulso")
            else:
                click.echo(f"{servico}: último pulso {pulsos.hora(ultimos[servico])}, "
                           f"{'atrasado' if servico in atrasados else 'em dia'}")
        b, l = pulsos.resumo_travas(settings.demands_db, agora)
        click.echo(f"Travas do banco hoje: {b} bloqueios, {l} esperas lentas.")
        return
    pulsos.bater(settings.demands_db, "vigia", agora)  # fica fora de ESPERADOS: o vigia não se vigia
    # direto pelo Telegram, sem outbox nem pausa: o vigia precisa avisar justamente quando o despachante caiu
    try:
        for texto in pulsos.vigiar(settings.demands_db, agora, avisos.enviar):
            click.echo(f"vigia: {texto}")
    except (avisos.AvisoFalhou, avisos.AvisoIncerto) as exc:
        click.echo(f"vigia: o aviso não saiu ({exc}); a próxima volta tenta de novo", err=True)
        raise SystemExit(1)


@cli.group("descoberta")
def descoberta_grupo():
    """Descoberta (camada 2): sinais medidos viram demandas em intake, sem triagem; nada anda sozinho."""


@descoberta_grupo.command("rodar")
def descoberta_rodar():
    """Abre as demandas dos sinais novos (timer de hora em hora) e imprime os ids."""
    from datetime import datetime, timezone
    from core import descoberta, pulsos
    svc, _ = _servico_demandas()
    for dem in descoberta.rodar(svc, settings.demands_db, datetime.now(timezone.utc)):
        click.echo(dem)
    pulsos.bater(settings.demands_db, "descoberta", datetime.now(timezone.utc))


@descoberta_grupo.command("sinais")
def descoberta_sinais():
    """Lista os sinais de cada fonte com a chave (origem/assunto), sem gravar nada."""
    from datetime import datetime, timezone
    from core import descoberta
    from core.nucleo import banco
    banco.preparar(settings.demands_db)
    for s in descoberta.sinais(settings.demands_db, datetime.now(timezone.utc)):
        click.echo(f"{s.origem}/{s.assunto}: {s.titulo}")


@cli.group("orquestrador")
def orquestrador_grupo():
    """Orquestrador (camada 4): leva a demanda aprovada pelo dono no OpenBot, e o portão em código decide."""


@orquestrador_grupo.command("volta")
@click.option("--relay", default="/run/huggsos-openbot/relay.sock", show_default=True, help="Socket do relay do OpenBot")
def orquestrador_volta(relay):
    """Uma volta (timer de 10 min): política, envio da fase ao dono, consulta e portão; imprime o que mudou."""
    from datetime import datetime, timezone
    from core import orquestrador, ponte, pulsos
    from core.agente import servico
    from core.local_tasks.answer import default_budget_tracker
    from core.local_tasks.profile import load_profile
    svc, _ = _servico_demandas()
    perfil = load_profile()
    tracker = default_budget_tracker(perfil) if perfil.budget is not None else None
    estimativa = perfil.budget.por_demanda_usd if perfil.budget is not None else 0.0
    agora = datetime.now(timezone.utc)
    # sem orçamento no perfil, o disponível é 0: nada é mandado ao dono
    disp = servico.disponivel(settings.demands_db, tracker, agora) if tracker else 0.0
    donos = [n.strip() for n in os.environ.get("HUGGSOS_DONOS", "").split(",") if n.strip()]
    for dem, estado in orquestrador.volta(svc, settings.demands_db, ponte.RelaySocket(relay), agora, donos=donos,
                                          disponivel_usd=disp, estimativa_usd=estimativa).items():
        click.echo(f"{dem}: {estado}")
    pulsos.bater(settings.demands_db, "orquestrador", datetime.now(timezone.utc))


@cli.group("digest")
def digest_grupo():
    """Digest diário às 8h: o que andou, o que espera você, o lote e as medidas."""


@digest_grupo.command("enviar")
def digest_enviar():
    """Enfileira o digest de hoje; rodar de novo no mesmo dia não manda outro."""
    from datetime import datetime, timezone
    from core import digest
    svc, _ = _servico_demandas()
    ok = digest.enfileirar_digest(settings.demands_db, svc, datetime.now(timezone.utc))
    click.echo("digest enfileirado" if ok else "digest de hoje já tinha saído")


@cli.group("lote")
def lote_grupo():
    """Lote de merge (Fase 7): aplica o item que o mantenedor aprovou no pedido do digest."""


_LOTE_AVISADO: set = set()  # o despachante chama a cada ciclo: o mesmo aviso de configuração sai uma vez por processo


def _aplicar_lote(relatar) -> dict:
    """Merge, suíte, push e deploy das confirmações aprovadas; desligado ou sem configuração, só registra."""
    from datetime import datetime, timezone
    from core import merge_lote, orquestrador
    if not merge_lote.ligado():
        relatar("merge do lote desligado (HUGGSOS_MERGE_LOTE): nada aplicado")
        return {}
    cfg = orquestrador.config_executor()
    try:
        deploy = json.loads(os.environ.get("HUGGSOS_DEPLOY", "").strip() or "null")
    except ValueError:
        deploy = False
    deploy_ok = deploy is None or (isinstance(deploy, list) and deploy and all(isinstance(x, str) for x in deploy))
    if cfg is None or not deploy_ok:
        aviso = "lote sem configuração: HUGGSOS_REPO, HUGGSOS_TESTES e HUGGSOS_DEPLOY (opcional) em lista JSON"
        if aviso not in _LOTE_AVISADO:
            _LOTE_AVISADO.add(aviso)
            relatar(aviso)
        return {}
    return merge_lote.aplicar_aprovadas(settings.demands_db, datetime.now(timezone.utc), repo=cfg["repo"],
                                        principal=cfg["base"], deploy=deploy, comando_testes=cfg["comando_testes"],
                                        relatar=relatar)


@lote_grupo.command("aplicar")
def lote_aplicar():
    """Aplica as confirmações de lote aprovadas (o despachante chama ao ver uma); imprime o estado de cada item."""
    from core.nucleo import banco
    banco.preparar(settings.demands_db)
    for dem, estado in _aplicar_lote(click.echo).items():
        click.echo(f"{dem}: {estado}")


@cli.group("coletor")
def coletor_grupo():
    """Coletores (Telegram e commits) e sugestões por recorrência (Fase 7)."""


@coletor_grupo.command("rodar")
@click.option("--sem-telegram", is_flag=True, help="A ponte já lê o Telegram: só um consumidor de getUpdates por bot")
def coletor_rodar(sem_telegram):
    """Coleta as mensagens do mantenedor ao bot e os commits de HUGGSOS_REPOS, e propõe os assuntos recorrentes."""
    from datetime import datetime, timezone
    from core import coletores, pulsos, recorrencia
    from core.avisos import AvisoFalhou
    agora = datetime.now(timezone.utc)
    falhou = False
    try:
        if not sem_telegram:
            click.echo(f"telegram: {coletores.coletar_telegram(settings.demands_db, agora)} mensagens novas")
    except AvisoFalhou as exc:
        click.echo(f"telegram: não coletou ({exc})", err=True)
        falhou = True
    click.echo(f"commits: {coletores.coletar_commits(settings.demands_db, coletores.repos_configurados(), agora)} novos")
    criadas = recorrencia.detectar(settings.demands_db, settings.vault_dir, agora)
    click.echo(f"sugestões novas: {len(criadas)}")
    pulsos.bater(settings.demands_db, "coletor", datetime.now(timezone.utc))
    if falhou:
        raise SystemExit(1)


@coletor_grupo.command("utilidade")
@click.option("--dias", default=30, show_default=True, type=click.IntRange(1, 365))
@click.option("--minimo", default=0.5, show_default=True, type=float, help="Sai 1 abaixo disto")
def coletor_utilidade(dias, minimo):
    """Sugestões aprovadas sobre respondidas; o portão da Fase 7 é 50%."""
    from datetime import datetime, timezone
    from core import recorrencia
    aprovadas, respondidas, pendentes = recorrencia.utilidade(settings.vault_dir, datetime.now(timezone.utc), dias)
    if not respondidas:
        click.echo(f"nenhuma sugestão respondida nos últimos {dias} dias ({pendentes} pendentes)")
        raise SystemExit(2)
    click.echo(f"{aprovadas} de {respondidas} sugestões úteis ({aprovadas / respondidas:.0%}), {pendentes} pendentes;"
               f" mínimo {minimo:.0%}")
    if aprovadas / respondidas < minimo:
        raise SystemExit(1)


@cli.group("briefing")
def briefing_grupo():
    """Briefing diário (até 5 itens) e relatório semanal pelo Telegram (Fase 6)."""


@briefing_grupo.command("enviar")
def briefing_enviar():
    """Enfileira o briefing de hoje; rodar de novo no mesmo dia não manda outro."""
    from datetime import datetime, timezone
    from core import briefing
    svc, _ = _servico_demandas()
    aid = briefing.enfileirar_briefing(settings.demands_db, svc, datetime.now(timezone.utc))
    click.echo("briefing de hoje já tinha saído" if aid is None else f"briefing enfileirado (avaliação {aid})")


@briefing_grupo.command("ver")
def briefing_ver():
    """Mostra o briefing que sairia agora, sem enviar."""
    from datetime import datetime, timezone
    from core import briefing
    svc, _ = _servico_demandas()
    agora = datetime.now(timezone.utc)
    click.echo(briefing.texto_do_briefing(briefing.itens(settings.demands_db, svc, agora)[:briefing.MAX_ITENS], agora))


@briefing_grupo.command("semanal")
def briefing_semanal():
    """Enfileira o relatório da semana; uma vez por semana."""
    from datetime import datetime, timezone
    from core import briefing
    ok = briefing.enfileirar_relatorio(settings.demands_db, datetime.now(timezone.utc))
    click.echo("relatório enfileirado" if ok else "o relatório desta semana já tinha saído")


@briefing_grupo.command("concordancia")
@click.option("--dias", default=30, show_default=True, type=click.IntRange(1, 365))
@click.option("--minimo", default=0.8, show_default=True, type=float, help="Sai 1 abaixo disto")
@click.option("--cobertura", default=0.8, show_default=True, type=float,
              help="Fração mínima dos itens enviados que foi avaliada; abaixo, sai 1")
def briefing_concordancia(dias, minimo, cobertura):
    """Itens do briefing avaliados como úteis; o portão da Fase 6 é 80% em um mês."""
    from datetime import datetime, timezone
    from core import briefing
    uteis, total, enviados = briefing.concordancia(settings.demands_db, datetime.now(timezone.utc), dias)
    if not total:
        click.echo(f"nenhum item avaliado nos últimos {dias} dias")
        raise SystemExit(2)
    click.echo(f"{uteis} de {total} itens úteis ({uteis / total:.0%}) nos últimos {dias} dias; mínimo {minimo:.0%}")
    click.echo(f"avaliados {total} de {enviados} itens enviados ({total / enviados:.0%}); mínimo {cobertura:.0%}")
    if uteis / total < minimo or total / enviados < cobertura:
        raise SystemExit(1)


@confirmacao_grupo.command("ver")
@click.argument("id", type=int)
def confirmacao_ver(id):
    """Mostra a resposta de um pedido (ou 'aberto')."""
    from core.confirmacoes import Confirmacoes
    try:
        resposta, expira = Confirmacoes(settings.demands_db).situacao(id)
    except KeyError:
        click.echo(f"pedido {id} não existe")
        raise SystemExit(1)
    click.echo(f"pedido {id}: {resposta or 'aberto'} (vence {expira})")


@cli.group("ficha")
def ficha_grupo():
    """Fichas de projeto: documentação mínima, auditorias por etapa e processos."""


@ficha_grupo.command("nova")
@click.argument("slug")
@click.option("--nome", required=True, help="Nome do projeto, como aparece no resumo")
@click.option("--porte", required=True, type=click.Choice(ficha_core.PORTES), help="Define quais seções são obrigatórias")
def ficha_nova(slug, nome, porte):
    """Cria fichas/SLUG com os modelos das seções obrigatórias para o porte."""
    from datetime import date
    try:
        destino = ficha_core.criar(settings.fichas_dir, slug, nome, porte, date.today())
    except ficha_core.FichaRecusada as recusa:
        click.echo(f"Recusado: {recusa}")
        raise SystemExit(1)
    click.echo(f"Ficha criada em {destino}. Preencha as seções e rode: cli.py ficha validar {slug}")


@ficha_grupo.command("validar")
@click.argument("slug", required=False)
def ficha_validar(slug):
    """Valida uma ficha (ou todas); sai com 1 se houver problema."""
    if slug:
        pasta = settings.fichas_dir / slug
        if not re.match(r"^[a-z0-9][a-z0-9-]*$", slug) or not pasta.is_dir():
            click.echo(f"Ficha não encontrada: {slug}")
            raise SystemExit(1)
        resultados = [ficha_core.validar(pasta, settings.base_dir)]
    else:
        resultados = ficha_core.validar_todas(settings.fichas_dir, settings.base_dir)
        if not resultados:
            click.echo("Nenhuma ficha encontrada.")
    rotulos = {"ok": "ok", "nao_se_aplica": "não se aplica", "problema": "problema"}
    for r in resultados:
        click.echo(f"{r.slug}: {'válida' if r.valida else 'com problemas'}, situação {r.situacao}")
        for s in r.secoes:
            click.echo(f"  {s.numero:>2}  {ficha_core.ARQUIVOS[s.numero]:<22} {rotulos[s.situacao]}")
        for problema in r.problemas + [p for s in r.secoes for p in s.problemas]:
            click.echo(f"  - {problema}")
    raise SystemExit(0 if all(r.valida for r in resultados) else 1)


_ERROS_SESSAO = {
    "ocupado": ("a sessão está ocupada com outra mensagem", 2),
    "inexistente": ("sessão inexistente", 1),
    "sem_token": ("o lançador está sem token do Claude", 1),
    "pedido_invalido": ("pedido inválido", 1),
    "projeto_desconhecido": ("projeto desconhecido", 1),
    "interno": ("erro interno do lançador", 1),
}


def _caminho_lancador() -> Path:
    # pasta própria (RuntimeDirectory do lançador): /run/huggsos é do painel e só o cerebro atravessa
    return Path(os.environ.get("HUGGSOS_LANCADOR_SOCK", "/run/huggsos-lancador/lancador.sock"))


def _pedir_sessao(pedido, ao_receber=None, avaliar=True):
    """Manda o pedido ao lançador e devolve o código de saída; `ao_receber(resposta)` vê cada linha antes do fim.

    Com `avaliar`, o fluxo de uma mensagem decide o código: limite de uso 3 (vence o erro que vem junto), erro da
    sessão ou `fim` com `is_error` 1. Sem ele (eventos gravados) as linhas só passam."""
    caminho = _caminho_lancador()
    volta, fim, erro, limite = None, None, None, False
    if not hasattr(socket, "AF_UNIX"):  # Windows sem socket Unix
        click.echo("Erro: lançador não está rodando", err=True)
        return 1
    try:
        for resposta in lancador_cliente.pedir(caminho, pedido):
            if "erro" in resposta:
                msg, codigo = _ERROS_SESSAO.get(resposta["erro"], (resposta["erro"], 1))
                click.echo(f"Erro: {msg}", err=True)
                return codigo
            if "fim" in resposta:
                break
            tipo, dados = (resposta.get("tipo") if avaliar else None), resposta.get("dados") or {}
            if tipo == "limite_uso":
                limite, volta = limite or isinstance(resposta.get("dados"), dict), dados.get("volta") or volta  # dados malformado não conta
            elif tipo == "erro":
                erro = erro or dados.get("erro") or "a sessão falhou"
            elif tipo == "fim":
                fim = dados
                if dados.get("is_error"):
                    erro = erro or dados.get("resultado") or "a sessão terminou com erro"
            if ao_receber:
                ao_receber(resposta)
    except lancador_cliente.RespostaIncompleta:
        click.echo("Erro: o lançador fechou a conexão sem terminar a resposta", err=True)
        return 1
    except OSError:
        click.echo("Erro: lançador não está rodando", err=True)
        return 1
    if limite:
        click.echo("Limite de uso atingido" + (f"; volta em {volta}" if volta is not None else ""), err=True)
        return 3
    if erro is not None:
        click.echo(f"Erro: {erro}", err=True)
        return 1
    if fim is not None:
        click.echo(f"{fim.get('turnos')} turnos, custo US$ {fim.get('custo_usd')}")
    return 0


@cli.group("sessao")
def sessao_grupo():
    """Sessões do Claude Code no lançador (socket Unix; HUGGSOS_LANCADOR_SOCK)."""


@sessao_grupo.command("abrir")
@click.option("--base", default="main", show_default=True)
def sessao_abrir(base):
    """Abre uma sessão e imprime o id."""
    raise SystemExit(_pedir_sessao(
        {"pedido": "abrir", "projeto": "huggsos", "base": base},
        lambda r: click.echo(r["sessao"]) if "sessao" in r else None))


@sessao_grupo.command("enviar")
@click.argument("id")
@click.argument("texto")
def sessao_enviar(id, texto):
    """Envia TEXTO à sessão e imprime a resposta à medida que chega."""
    raise SystemExit(_pedir_sessao(
        {"pedido": "mensagem", "sessao": id, "texto": texto},
        lambda r: click.echo((r.get("dados") or {}).get("texto", "")) if r.get("tipo") == "texto" else None))


@sessao_grupo.command("interromper")
@click.argument("id")
def sessao_interromper(id):
    """Libera uma sessão presa: para o contêiner dela e a deixa `parada`."""
    raise SystemExit(_pedir_sessao({"pedido": "interromper", "sessao": id}))


@sessao_grupo.command("eventos")
@click.argument("id")
@click.option("--desde", default=0, type=int, show_default=True)
def sessao_eventos(id, desde):
    """Imprime os eventos da sessão, um JSON por linha."""
    raise SystemExit(_pedir_sessao(
        {"pedido": "eventos", "sessao": id, "desde": desde},
        lambda r: click.echo(json.dumps(r, ensure_ascii=False)), avaliar=False))


@sessao_grupo.command("lancador")
@click.option("--banco", default="/var/lib/huggsos-lancador/sessoes.db", show_default=True, type=click.Path(path_type=Path),
              help="Banco próprio do lançador; os outros serviços leem pelo pedido `eventos`, não pelo arquivo")
@click.option("--raiz", default="/var/lib/huggsos-lancador/sessoes", show_default=True, type=click.Path(path_type=Path),
              help="Raiz das sessões: worktrees/, estado/ e sockets/")
@click.option("--socket", "caminho_socket", type=click.Path(path_type=Path), default=None,
              help="Padrão: HUGGSOS_LANCADOR_SOCK ou /run/huggsos-lancador/lancador.sock")
@click.option("--token", "caminho_token", type=click.Path(path_type=Path), default=None,
              help="Arquivo do token; padrão: $CREDENTIALS_DIRECTORY/claude-token (LoadCredential do systemd)")
def sessao_lancador(banco, raiz, caminho_socket, caminho_token):
    """Roda o lançador (serviço huggsos-lancador): único processo que lê o token e chama o podman."""
    from core.sessoes_claude import lancador
    from core.sessoes_claude.servico import SemToken
    if caminho_token is None:
        credenciais = os.environ.get("CREDENTIALS_DIRECTORY")
        if not credenciais:
            click.echo("Erro: sem token do Claude (nem --token nem CREDENTIALS_DIRECTORY)", err=True)
            raise SystemExit(1)
        caminho_token = Path(credenciais) / "claude-token"
    try:
        lancador.ler_token(caminho_token)  # só confere na partida; o valor é relido a cada processo
    except SemToken as exc:
        click.echo(f"Erro: sem token do Claude em {caminho_token}: {exc}", err=True)
        raise SystemExit(1)
    try:
        servico = lancador.montar_servico(banco, raiz, caminho_token)
    except RuntimeError as exc:
        click.echo(f"Erro: {exc}", err=True)
        raise SystemExit(1)
    lancador.servir(caminho_socket or _caminho_lancador(), servico)


if __name__ == "__main__":
    # No Windows o click expande curingas dos argumentos; uma pergunta com "*" viraria lista de arquivos.
    cli(windows_expand_args=False)
