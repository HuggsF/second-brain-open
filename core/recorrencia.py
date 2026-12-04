"""Detector de recorrência: um termo que volta em pelo menos 3 dias distintos de 14 vira uma sugestão na caixa de entrada.

A sugestão é uma proposta do `inbox` com origem `coletor`; o mantenedor aprova (vira nota) ou recusa. A utilidade é
aprovadas sobre respondidas, lida do próprio vault: o portão da Fase 7 é 50%.
"""
from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from core import coletores, inbox, pausa
from core.briefing import BRASILIA
from core.nucleo import banco

ORIGEM = "coletor"
JANELA_DIAS = 14
MIN_DIAS = 3
MAX_SUGESTOES = 3
REPETIR_APOS = timedelta(days=30)
_TABELA = "CREATE TABLE IF NOT EXISTS sugestoes (termo TEXT PRIMARY KEY, criada TEXT NOT NULL, arquivo TEXT NOT NULL)"
_PREFIXO = re.compile(r"^[a-z]+(\([^)]*\))?!?:\s*")  # feat(x): de Conventional Commits
_ENDERECO = re.compile(r"\b(?:https?://|www\.)\S+|\S+@\S+")
_PALAVRA = re.compile(r"[a-z0-9][a-z0-9-]{3,}[a-z0-9]")
# palavras comuns em português e verbos de mensagem de commit, que se repetem sem dizer assunto nenhum
_COMUNS = set("""
agora ainda antes aqui assim cada coisa como depois desde dessa desse disso entao essa esse esta este estou
fazer feito fica ficar isso mais mesmo muito nada nesse nessa onde outra outro para pela pelo porque pode
quando qual quem sobre sem todo toda todos tudo vamos voce voces tambem entre ate apos sempre nunca
adiciona adicionar corrige corrigir atualiza atualizar remove remover ajusta ajustar cria criar muda mudar
testes teste arquivo arquivos codigo commit merge branch revisao correcao correcoes docs
quero queria preciso precisa amanha ontem hoje semana obrigado obrigada valeu beleza certo talvez
https http github""".split())
# vocabulário do próprio sistema (pastas, peças, etapas): volta nos commits sem ser assunto novo
_SISTEMA = set("""
vault ficha fichas agente agentes demanda demandas diario nota notas proposta propostas inbox caixa coletor
coletores painel skill skills fase fases tarefa tarefas plano planos spec specs decisao decisoes adr
""".split()) | set(inbox.DESTINOS)


def _normal(texto: str) -> str:
    return unicodedata.normalize("NFKD", texto.lower()).encode("ascii", "ignore").decode("ascii")


def termos(texto: str) -> set[str]:
    texto = _ENDERECO.sub(" ", _PREFIXO.sub("", _normal(texto).strip()))
    return {t for t in _PALAVRA.findall(texto) if t not in _COMUNS and t not in _SISTEMA and not t.replace("-", "").isdigit()}


def _dia(quando: str) -> str:
    return datetime.fromisoformat(quando).astimezone(BRASILIA).date().isoformat()


def detectar(db_path: Path, vault: Path, agora: datetime) -> list[Path]:
    """Propõe até MAX_SUGESTOES termos recorrentes ainda não sugeridos nos últimos 30 dias; devolve os arquivos."""
    dias: dict[str, set[str]] = defaultdict(set)
    exemplos: dict[str, list[str]] = defaultdict(list)
    for fonte, quando, texto in coletores.recentes(db_path, agora - timedelta(days=JANELA_DIAS)):
        if pausa.comando(texto):
            continue
        dia = _dia(quando)
        for termo in termos(texto):
            if dia not in dias[termo]:
                exemplos[termo].append(f"{fonte}, {dia}: {texto.splitlines()[0][:150]}")
            dias[termo].add(dia)
    candidatos = sorted((t for t, d in dias.items() if len(d) >= MIN_DIAS), key=lambda t: (-len(dias[t]), t))
    c = banco.conectar(db_path)
    criados = []
    try:
        with c:
            c.execute(_TABELA)
        for termo in candidatos:
            if len(criados) >= MAX_SUGESTOES:
                break
            with c:
                ja = c.execute("SELECT criada, arquivo FROM sugestoes WHERE termo = ?", (termo,)).fetchone()
                # não repete em 30 dias, nem enquanto a anterior está no inbox sem resposta
                if ja and (ja[0] > (agora - REPETIR_APOS).isoformat() or (vault / ja[1]).exists()):
                    continue
                fontes = sorted({e.split(",")[0] for e in exemplos[termo]})
                corpo = (f"\"{termo}\" apareceu em {len(dias[termo])} dias diferentes dos últimos {JANELA_DIAS}"
                         f" ({', '.join(fontes)}). Vale virar nota, decisão ou demanda?\n\n"
                         "Aprove se a sugestão foi útil; recuse se não foi. A taxa de aprovação mede o coletor.")
                arquivo = inbox.propor(vault, ORIGEM, f"Assunto recorrente: {termo}", corpo,
                                       "\n".join(exemplos[termo][-5:])[:inbox.MAX_TRECHO], agora,
                                       meta={"origem": {"tipo": "coletor", "nome": "recorrencia"}}, db=db_path)
                # dentro da transação: se a linha não grava, a proposta fica, mas o termo pode voltar (aceitável)
                c.execute("INSERT INTO sugestoes (termo, criada, arquivo) VALUES (?, ?, ?) ON CONFLICT(termo)"
                          " DO UPDATE SET criada = excluded.criada, arquivo = excluded.arquivo",
                          (termo, agora.isoformat(), arquivo.relative_to(vault).as_posix()))
                criados.append(arquivo)
    finally:
        c.close()
    return criados


def utilidade(vault: Path, agora: datetime, dias: int = 30) -> tuple[int, int, int]:
    """(aprovadas, respondidas, pendentes) das sugestões do coletor criadas nos últimos *dias*."""
    desde = (agora - timedelta(days=dias)).astimezone(timezone.utc).isoformat()
    aprovadas = respondidas = pendentes = 0
    for caminho in Path(vault).rglob("*.md"):
        partes = caminho.relative_to(vault).parts
        if any(p.startswith(".") for p in partes):  # .trash, .obsidian
            continue
        try:
            if f"origem: {ORIGEM}" not in caminho.read_text(encoding="utf-8"):
                continue
            dados = inbox._ler_frente(caminho)
        except Exception:  # nota ilegível não derruba a conta
            continue
        if dados.get("origem") != ORIGEM or str(dados.get("coletado_em", "")) < desde:
            continue
        # a pasta diz a resposta: o status de uma nota aprovada pode mudar depois (arquivada, por exemplo)
        if partes[0] == inbox.PASTA:
            if inbox.RECUSADAS in partes:
                respondidas += 1
            else:
                pendentes += dados.get("status") == "proposta"
        else:
            respondidas += 1
            aprovadas += 1
    return aprovadas, respondidas, pendentes
