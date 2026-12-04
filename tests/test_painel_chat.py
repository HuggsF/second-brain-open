"""Rota /api/chat do painel: só responde, com fontes, e o teto do papel vale antes de qualquer chamada paga."""
import hashlib
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

import pytest
from starlette.testclient import TestClient

from config import settings
from core.acesso import Identidade
from core.budget import BudgetConfig, BudgetTracker, registrar_gasto_do_papel, restante_do_papel
from core.chunker import MarkdownChunker
from core.cost import CostRecord
from core.indice_texto import IndiceTexto
from core.local_tasks.answer import AnswerResult
from core.retriever import BrainRetriever

MANTENEDOR = Identidade("mantenedor@exemplo.test", "mantenedor")
COLABORADORA = Identidade("pessoa@exemplo.test", "colaboradora")
NOTAS = {
    "fichas/portal/ficha.md": "---\nslug: portal\nnome: Portal\npapeis: [colaboradora]\n---\n# Portal\n\n"
                              "## Fila\n\nPedidos do portal seguem a fila de despacho.\n",
    "fichas/segredo/ficha.md": "---\nslug: segredo\nnome: Segredo\n---\n# Segredo\n\n"
                               "## Fila\n\nPedidos do segredo usam MARCAALHEIA na fila de despacho.\n",
}


def _custo(usd):
    return CostRecord(model="m", tier="cloud", tokens_in=10, tokens_out=5, ms=1, paid_equivalent_usd=usd,
                      provider="p", actual_usd=usd)


class Gerador:
    def __init__(self, usd=0.01):
        self.chamadas = []
        self.usd = usd

    def __call__(self, sistema, usuario):
        self.chamadas.append(usuario)
        return AnswerResult("ok", "resposta fictícia", None, "p", _custo(self.usd))


@pytest.fixture
def chat(tmp_path):
    from backend import painel_api
    vault = tmp_path / "vault"
    itens = []
    for rel, texto in NOTAS.items():
        arq = vault / rel
        arq.parent.mkdir(parents=True, exist_ok=True)
        arq.write_text(texto, encoding="utf-8")
        raw = arq.read_bytes()
        sha = hashlib.sha256(raw).hexdigest()
        trechos = MarkdownChunker().chunk_bytes(raw, rel, vault)
        for t in trechos:
            t["metadata"]["doc_sha256"] = sha
            t["metadata"]["space_id"] = "principal"
        itens.append((rel, sha, trechos))
    indice = IndiceTexto(tmp_path / "i.db")
    indice.reconstruir(itens)
    gerador = Gerador()
    retriever = BrainRetriever(store=indice, vault_dir=vault, generator=gerador)
    db = tmp_path / "budget.db"
    tracker = BudgetTracker(db, BudgetConfig(daily_usd=5.0, monthly_usd=50.0, colaboradora_dia_usd=0.05))
    trocas = [mock.patch.object(settings, "space_id", "principal"),
              mock.patch.object(settings, "retrieval_min_score", 0.0),
              mock.patch.object(settings, "retrieval_max_drop", 1.0),
              mock.patch.object(settings, "retrieval_max_per_doc", 1),
              mock.patch.object(settings, "fichas_dir", vault / "fichas"),
              mock.patch.object(settings, "vault_dir", vault),
              mock.patch.object(settings, "demands_db", tmp_path / "demands.db"),
              mock.patch.object(painel_api, "_retriever", lambda: retriever),
              mock.patch.object(painel_api, "_orcamento", lambda: tracker),
              mock.patch.object(painel_api, "_db_orcamento", lambda: db)]
    for t in trocas:
        t.start()
    yield (lambda ident: TestClient(painel_api.criar_app(web_dir=tmp_path / "web", identificador=lambda t: ident)),
           gerador, db, tracker)
    for t in trocas:
        t.stop()
    tracker.close()


def test_chat_responde_com_fontes(chat):
    cliente, gerador, db, _ = chat
    r = cliente(MANTENEDOR).post("/api/chat", json={"pergunta": "pedidos fila despacho"})
    assert r.status_code == 200
    j = r.json()
    assert j["resposta"] == "resposta fictícia"
    assert j["custo_usd"] == 0.01
    assert {f["file_path"] for f in j["fontes"]} == {"fichas/portal/ficha.md", "fichas/segredo/ficha.md"}
    assert len(gerador.chamadas) == 1
    # mantenedor não tem teto e o gasto dele não entra no teto da colaboradora
    assert restante_do_papel(db, BudgetConfig(colaboradora_dia_usd=0.05), "colaboradora",
                             datetime.now(timezone.utc)) == 0.05


def test_chat_teto_esgotado_429_sem_chamada(chat):
    cliente, gerador, db, _ = chat
    registrar_gasto_do_papel(db, "colaboradora", 0.05, "t0")
    r = cliente(COLABORADORA).post("/api/chat", json={"pergunta": "pedidos fila despacho"})
    assert r.status_code == 429
    assert r.json() == {"erro": "teto do chat atingido"}
    assert gerador.chamadas == []


def test_chat_colaboradora_nao_recebe_fonte_alheia(chat):
    cliente, gerador, db, _ = chat
    r = cliente(COLABORADORA).post("/api/chat", json={"pergunta": "pedidos fila despacho"})
    assert r.status_code == 200
    assert [f["file_path"] for f in r.json()["fontes"]] == ["fichas/portal/ficha.md"]
    assert len(gerador.chamadas) == 1
    assert "MARCAALHEIA" not in gerador.chamadas[0]
    assert "MARCAALHEIA" not in r.text
    # o gasto foi para o teto do papel
    assert restante_do_papel(db, BudgetConfig(colaboradora_dia_usd=0.05), "colaboradora",
                             datetime.now(timezone.utc)) == pytest.approx(0.04)


def test_chat_pergunta_vazia_400(chat):
    cliente, gerador, _, _ = chat
    c = cliente(MANTENEDOR)
    for corpo in ({"pergunta": "  "}, {}, {"pergunta": "x" * 4001}):
        assert c.post("/api/chat", json=corpo).status_code == 400
    assert gerador.chamadas == []
