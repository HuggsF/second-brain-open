"""Rota /api/chat do painel: só responde, com fontes, e o teto do papel vale antes de qualquer chamada paga."""
import uuid
import sqlite3
from types import SimpleNamespace
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

import pytest
from starlette.testclient import TestClient

from config import settings
from core.acesso import Identidade
from core.budget import BudgetConfig, BudgetTracker, restante_do_papel
from core.cost import CostRecord
from core.indice_texto import IndiceTexto
from core.local_tasks.ollama_client import Completion
from core.local_tasks.providers import FallbackClient, ProviderSpec
from core.local_tasks.answer import AnswerResult
from core.retriever import BrainRetriever
from ingestion.sync import SyncEngine


def _gasto_do_papel(db, papel, usd, agora=None):
    """Gasto do papel como a produção grava: `BudgetTracker.record` com `sender="papel:<papel>"`."""
    t = BudgetTracker(db, BudgetConfig())
    t.record(CostRecord(model="m", tier="cloud", tokens_in=0, tokens_out=0, ms=0, paid_equivalent_usd=usd,
                        actual_usd=usd), envelope_id=uuid.uuid4().hex, sender=f"papel:{papel}",
             ts=agora.isoformat() if agora else None)
    t.close()


MANTENEDOR = Identidade("mantenedor@exemplo.test", "mantenedor")
COLABORADORA = Identidade("pessoa@exemplo.test", "colaboradora")
FICHAS = {
    "portal/ficha.md": "---\nslug: portal\nnome: Portal\npapeis: [colaboradora]\n---\n# Portal\n\n"
                              "## Fila\n\nPedidos do portal seguem a fila de despacho.\n",
    "segredo/ficha.md": "---\nslug: segredo\nnome: Segredo\n---\n# Segredo\n\n"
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


def _montar(tmp_path):
    """Vault e fichas em pastas irmãs (como numa instalação real), indexados pelo sync de verdade."""
    vault, fichas = tmp_path / "vault", tmp_path / "fichas"
    (vault / "systems").mkdir(parents=True)
    (vault / "systems" / "nota.md").write_text("# Nota\n\n## Fila\n\nTexto geral da base.\n", encoding="utf-8")
    for rel, texto in FICHAS.items():
        arq = fichas / rel
        arq.parent.mkdir(parents=True, exist_ok=True)
        arq.write_text(texto, encoding="utf-8")
    (fichas / "_modelos").mkdir()
    (fichas / "_modelos" / "ficha.md").write_text("# Modelo\n\nPedidos fila despacho modelo.\n", encoding="utf-8")
    indice = IndiceTexto(tmp_path / "i.db")
    SyncEngine(lock_path=tmp_path / "sync.lock", store=indice, vault_dir=vault, fichas_dir=fichas).sync_vault(
        verbose=False)
    return vault, fichas, indice


@pytest.fixture
def chat(tmp_path):
    from backend import painel_api
    vault, fichas, indice = _montar(tmp_path)
    gerador = Gerador()
    retriever = BrainRetriever(store=indice, vault_dir=vault, fichas_dir=fichas, generator=gerador)
    db = tmp_path / "budget.db"
    tracker = BudgetTracker(db, BudgetConfig(daily_usd=5.0, monthly_usd=50.0, colaboradora_dia_usd=0.05))
    trocas = [mock.patch.object(settings, "space_id", "principal"),
              mock.patch.object(settings, "retrieval_min_score", 0.0),
              mock.patch.object(settings, "retrieval_max_drop", 1.0),
              mock.patch.object(settings, "retrieval_max_per_doc", 1),
              mock.patch.object(settings, "fichas_dir", fichas),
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
    assert {"fichas/portal/ficha.md", "fichas/segredo/ficha.md"} <= {f["file_path"] for f in j["fontes"]}
    assert len(gerador.chamadas) == 1
    assert not any("modelos" in f["file_path"] for f in j["fontes"])
    # mantenedor não tem teto e o gasto dele não entra no teto da colaboradora
    assert restante_do_papel(db, BudgetConfig(colaboradora_dia_usd=0.05), "colaboradora",
                             datetime.now(timezone.utc)) == 0.05


def test_chat_teto_esgotado_429_sem_chamada(chat):
    cliente, gerador, db, _ = chat
    _gasto_do_papel(db, "colaboradora", 0.05)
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


def test_chat_pergunta_vazia_400(chat):
    cliente, gerador, _, _ = chat
    c = cliente(MANTENEDOR)
    for corpo in ({"pergunta": "  "}, {}, {"pergunta": "x" * 4001}):
        assert c.post("/api/chat", json=corpo).status_code == 400
    assert gerador.chamadas == []


def test_chat_gasto_entra_uma_vez_como_papel(tmp_path, monkeypatch):
    """Gerador de verdade (cliente falso): uma linha em cost_log, `papel:colaboradora`, e o teto passa a valer."""
    from backend import painel_api
    vault, fichas, indice = _montar(tmp_path)
    db = tmp_path / "budget.db"
    cfg = BudgetConfig(daily_usd=5.0, monthly_usd=50.0, colaboradora_dia_usd=0.000005)
    tracker = BudgetTracker(db, cfg)
    nuvem = ProviderSpec(kind="openai_compatible", name="nuvem", model="m", base_url="http://nuvem.invalid",
                         api_key_env="CHAT_TEST_KEY", price={"input": 1.0, "output": 2.0})

    class Cliente:
        def chat(self, model, system, user, schema):
            return Completion(text='{"answer": "ok"}', tokens_in=3, tokens_out=1, ms=1, model=model)

    perfil = SimpleNamespace(name="t", local_model="m", timeout_seconds=30, retries=0, paid_reference={},
                             providers=(nuvem,), keep_alive="1m", budget=cfg)
    monkeypatch.setenv("CHAT_TEST_KEY", "x")
    monkeypatch.setattr("core.local_tasks.profile.load_profile", lambda *a, **k: perfil)
    monkeypatch.setattr("core.retriever.default_budget_tracker", lambda p: tracker)
    monkeypatch.setattr("core.local_tasks.answer.build_client", lambda p: FallbackClient([(nuvem, Cliente())]))
    monkeypatch.setattr("core.conversa.BrainRetriever", lambda **kw: BrainRetriever(
        store=indice, vault_dir=vault, fichas_dir=fichas, **kw))
    for nome, valor in (("space_id", "principal"), ("retrieval_min_score", 0.0), ("retrieval_max_drop", 1.0),
                        ("retrieval_max_per_doc", 1), ("fichas_dir", fichas), ("vault_dir", vault),
                        ("demands_db", tmp_path / "demands.db")):
        monkeypatch.setattr(settings, nome, valor)
    monkeypatch.setattr(painel_api, "_retriever", lambda: None)
    monkeypatch.setattr(painel_api, "_orcamento", lambda: BudgetTracker(db, cfg))
    monkeypatch.setattr(painel_api, "_db_orcamento", lambda: db)
    c = TestClient(painel_api.criar_app(web_dir=tmp_path / "web", identificador=lambda t: COLABORADORA))
    r = c.post("/api/chat", json={"pergunta": "pedidos fila despacho"})
    assert r.status_code == 200 and r.json()["custo_usd"] > 0
    linhas = sqlite3.connect(db).execute("select sender from cost_log").fetchall()
    assert linhas == [("papel:colaboradora",)]
    assert c.post("/api/chat", json={"pergunta": "pedidos fila despacho"}).status_code == 429
    tracker.close()


def test_sync_indexa_fichas_fora_do_vault(tmp_path):
    _, _, indice = _montar(tmp_path)
    arquivos = set(indice.manifesto())
    assert {"systems/nota.md", "fichas/portal/ficha.md", "fichas/segredo/ficha.md"} == arquivos


def test_nota_com_caminho_de_ficha_nao_abre_nem_escapa(chat):
    cliente, *_ = chat
    c = cliente(MANTENEDOR)
    for caminho in ("fichas/portal/ficha.md", "fichas/../../segredo.md", "fichas/%2e%2e/x.md"):
        assert c.get("/api/nota", params={"caminho": caminho}).status_code == 404


def test_nota_do_vault_em_pasta_fichas_nao_vira_ficha(tmp_path):
    """Fichas fora do vault + `vault/fichas/portal/`: a nota do vault teria a chave de uma ficha visível.
    O sync recusa (nada some calado) e a nota nunca chega às fontes nem ao prompt da colaboradora."""
    from core.conversa import responder
    from core.hasher import ColisaoDeFichas
    vault, fichas = tmp_path / "vault", tmp_path / "fichas"
    (vault / "fichas" / "portal").mkdir(parents=True)
    (vault / "fichas" / "portal" / "infiltrada.md").write_text(
        "# Infiltrada\n\n## Fila\n\nPedidos fila despacho MARCAVAULT.\n", encoding="utf-8")
    (fichas / "portal").mkdir(parents=True)
    (fichas / "portal" / "ficha.md").write_text(FICHAS["portal/ficha.md"], encoding="utf-8")
    indice = IndiceTexto(tmp_path / "i.db")
    with pytest.raises(ColisaoDeFichas, match="fichas/portal/infiltrada.md"):
        SyncEngine(lock_path=tmp_path / "sync.lock", store=indice, vault_dir=vault, fichas_dir=fichas).sync_vault(
            verbose=False)
    assert "fichas/portal/infiltrada.md" not in indice.manifesto()
    gerador = Gerador()
    with mock.patch.object(settings, "retrieval_min_score", 0.0), mock.patch.object(settings, "retrieval_max_drop", 1.0):
        r = responder("pedidos fila despacho", None, COLABORADORA, pastas=["fichas/portal"],
                      retriever=BrainRetriever(store=indice, vault_dir=vault, fichas_dir=fichas, generator=gerador))
    assert "fichas/portal/infiltrada.md" not in [f["file_path"] for f in r["fontes"]]
    assert not any("MARCAVAULT" in u for u in gerador.chamadas)


def _base_lotada(tmp_path, n=40):
    """Muitas notas do vault que casam forte com a pergunta e uma só ficha visível que casa fraco."""
    vault, fichas = tmp_path / "vault", tmp_path / "fichas"
    (vault / "systems").mkdir(parents=True)
    for i in range(n):
        (vault / "systems" / f"nota{i:02d}.md").write_text(
            f"# Pedidos fila despacho {i}\n\n## Pedidos fila despacho\n\nPedidos fila despacho pedidos fila despacho "
            f"Zorblax.\n", encoding="utf-8")
    for rel, texto in FICHAS.items():
        (fichas / rel).parent.mkdir(parents=True, exist_ok=True)
        (fichas / rel).write_text(texto, encoding="utf-8")
    indice = IndiceTexto(tmp_path / "i.db")
    SyncEngine(lock_path=tmp_path / "sync.lock", store=indice, vault_dir=vault, fichas_dir=fichas).sync_vault(
        verbose=False)
    return vault, fichas, indice


def _responder_colaboradora(tmp_path, pergunta, n=40):
    from core.conversa import responder
    vault, fichas, indice = _base_lotada(tmp_path, n)
    with mock.patch.object(settings, "space_id", "principal"), \
            mock.patch.object(settings, "retrieval_min_score", 0.0), \
            mock.patch.object(settings, "retrieval_max_drop", 1.0), \
            mock.patch.object(settings, "retrieval_max_per_doc", 1):
        return responder(pergunta, None, COLABORADORA, pastas=["fichas/portal"],
                         retriever=BrainRetriever(store=indice, vault_dir=vault, fichas_dir=fichas, generator=Gerador()))


def test_chat_colaboradora_acha_a_ficha_numa_base_lotada(tmp_path):
    r = _responder_colaboradora(tmp_path, "pedidos fila despacho")
    assert [f["file_path"] for f in r["fontes"]] == ["fichas/portal/ficha.md"]


def test_chat_colaboradora_nao_sabe_se_termo_existe_em_nota_alheia(tmp_path):
    """`Zorblax` só existe em notas que ela não lê: a resposta é a mesma de um termo que não existe em lugar nenhum."""
    existe = _responder_colaboradora(tmp_path / "a", "pedidos fila despacho do Zorblax", n=2)
    inexistente = _responder_colaboradora(tmp_path / "b", "pedidos fila despacho do Quuxar", n=2)
    assert existe["status"] == inexistente["status"] == "sem_fontes"
    assert existe["fontes"] == inexistente["fontes"] == []
