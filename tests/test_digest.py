"""Digest diário: o que andou, o que espera o mantenedor, o lote e as medidas, numa mensagem só por dia."""
import json
from datetime import datetime, timedelta, timezone

import pytest

from core import digest, evidencias, orquestrador
from core.briefing import EFEITO_TEXTO
from core.demand_lifecycle import DemandLifecycleService, Phase
from core.eventos import registrar_em
from core.nucleo import banco
from core.portoes import Parecer

AGORA = datetime(2026, 12, 3, 11, 0, tzinfo=timezone.utc)  # 08:00 em Brasília


@pytest.fixture
def svc(tmp_path):
    s = DemandLifecycleService(tmp_path / "demands.db")
    banco.preparar(s.db_path)
    return s


def _sql(svc, sql, args=()):
    c = banco.conectar(svc.db_path)
    try:
        with c:
            c.execute(sql, args)
    finally:
        c.close()


def _triagem():
    return {"produto": "p", "t1": False, "t2": False, "t3": False, "t4": True, "trilha": "leve",
            "aprovada_por": "politica", "aprovada_em": AGORA.isoformat(), "criterios_de_aceite": ["x"]}


def _em(svc, fase):
    id = svc.create_demand(f"demanda em {fase.value}", "").id
    svc.update_artefact(id, "triagem", _triagem())
    for f in (Phase.SPIKE, Phase.SPEC, Phase.DEV)[:[Phase.SPIKE, Phase.SPEC, Phase.DEV].index(fase) + 1]:
        svc.transition(id, f, actor="teste")
    return id


def test_secoes(svc):
    db = svc.db_path
    c = banco.conectar(db)
    with c:
        registrar_em(c, "DEM-900", "fase.mudou", "orquestrador", {"fase_de": "spike", "fase_para": "spec"},
                     agora=AGORA - timedelta(hours=2))
        registrar_em(c, "DEM-901", "fase.mudou", "teste", {"fase_de": "spike", "fase_para": "spec"},
                     agora=AGORA - timedelta(hours=2))
        registrar_em(c, "DEM-902", "fase.mudou", "politica", {"fase_de": "intake", "fase_para": "spike"},
                     agora=AGORA - timedelta(hours=30))
    c.close()
    intake = svc.create_demand("na política", "").id
    _sql(svc, "INSERT INTO decisoes_politica (demanda, quando, aprova, motivos) VALUES (?, ?, 0, ?)",
         (intake, AGORA.isoformat(), json.dumps(["T3 = sim"])))
    dev = _em(svc, Phase.DEV)
    parada = _em(svc, Phase.SPIKE)
    svc.block_demand(parada, waiting_on="3 devoluções no portão de spike: achado sem causa", actor="orquestrador")
    desligada = _em(svc, Phase.SPIKE)
    _sql(svc, "INSERT INTO orquestrador_espera (demanda, motivo, quando) VALUES (?, 'dono desligado', ?)",
         (desligada, AGORA.isoformat()))
    evidencias.gravar(db, dev, "spike", "Esteira", Parecer(True, []), {}, AGORA)
    evidencias.gravar(db, dev, "spec", "Esteira", Parecer(False, ["x"]), {}, AGORA)
    _sql(svc, "INSERT INTO travas (dia, servico, bloqueios, lentas) VALUES ('2026-12-01', 'ponte', 2, 1)")
    _sql(svc, "INSERT INTO reservas (chave, estimado, real, status, criada, atualizada) VALUES"
              " ('a', 1, 0.25, 'liquidada', ?, ?)", (AGORA.isoformat(), AGORA.isoformat()))
    _sql(svc, "INSERT INTO descobertas (origem, assunto, demanda, criada) VALUES ('banco', 'pg', 'DEM-950', ?)",
         (AGORA.isoformat(),))
    juiz = _em(svc, Phase.DEV)
    svc.transition(juiz, Phase.REVIEW, actor="executor")
    travada = _em(svc, Phase.DEV)
    svc.block_demand(travada, waiting_on="3 devoluções no portão de dev: não reproduz", actor="executor")
    texto = digest.texto_do_digest(db, svc, AGORA)
    assert f"{juiz}: espera juiz" in texto and f"{juiz}: dev → review" in texto
    assert f"{travada}: bloqueada pelo executor: 3 devoluções no portão de dev" in texto
    assert "DEM-900: spike → spec" in texto and "DEM-901" not in texto and "DEM-902" not in texto
    assert f"{intake}: política recusou: T3 = sim" in texto
    assert f"{dev}: espera executor" in texto
    assert f"{parada}: bloqueada pelo orquestrador: 3 devoluções" in texto
    assert f"{desligada}: dono desligado" in texto
    assert "Esteira 1 de 2 no portão (50%)" in texto
    assert "2 bloqueios e 1 esperas lentas" in texto and "US$ 0.2500" in texto
    assert "Descoberta: 1 demandas abertas" in texto
    assert "Lote: nada para aprovar" in texto


def test_corta_em_3500_com_e_mais(svc, monkeypatch):
    linhas = [(f"DEM-{n:03d}", "dono desligado") for n in range(400)]
    monkeypatch.setattr(orquestrador, "esperando", lambda db: linhas)
    texto = digest.texto_do_digest(svc.db_path, svc, AGORA)
    assert len(texto) <= digest.MAX_TEXTO and "e mais " in texto and "Medidas" in texto


def test_uma_vez_por_dia(svc):
    assert digest.enfileirar_digest(svc.db_path, svc, AGORA) is True
    assert digest.enfileirar_digest(svc.db_path, svc, AGORA + timedelta(hours=3)) is False
    c = banco.conectar(svc.db_path)
    (efeito, dados), = c.execute("SELECT efeito, dados FROM outbox WHERE chave LIKE 'digest:%'").fetchall()
    c.close()
    assert efeito == EFEITO_TEXTO and json.loads(dados)["texto"].startswith("Digest de 03/12")
    assert digest.enfileirar_digest(svc.db_path, svc, AGORA + timedelta(days=1)) is True


def _item(n, verde=True):
    return digest.ItemLote(f"DEM-00{n}", "corrige o timeout", [("core/x.py", 10, 2), ("tests/test_x.py", 20, 0)],
                           "1 failed", "1 passed", "falhas por dia: 4 → 0", verde)


def test_lote_monta_item_e_botoes(svc):
    linhas = digest.linhas_do_lote([_item(1)])
    assert "DEM-001: corrige o timeout" in linhas[0]
    assert "2 arquivos, +30 -2" in linhas[0] and "antes: 1 failed" in linhas[0] and "depois: 1 passed" in linhas[0]
    assert "falhas por dia: 4 → 0" in linhas[0]
    c = banco.conectar(svc.db_path)
    with c:
        verdes = digest.botoes_do_lote(c, [_item(1), _item(2)], AGORA)
        misto = digest.botoes_do_lote(c, [_item(3), _item(4, verde=False)], AGORA)
    n = c.execute("SELECT COUNT(*) FROM aprovacoes WHERE tipo = 'acao'").fetchone()[0]
    c.close()
    assert [r for r, _ in verdes] == ["aprovar DEM-001", "aprovar DEM-002", "aprovar tudo"]
    assert [r for r, _ in misto] == ["aprovar DEM-003", "aprovar DEM-004"]
    assert n == 5 and all(isinstance(i, int) for _, i in verdes + misto)
