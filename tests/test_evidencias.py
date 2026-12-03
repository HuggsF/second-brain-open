"""Evidências: todo parecer de portão fica gravado com o que foi rodado, e a taxa por dono sai daqui."""
import json
from datetime import datetime, timedelta, timezone

from core import evidencias
from core.nucleo import banco
from core.portoes import Parecer

AGORA = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)


def test_grava_le_e_corta(tmp_path):
    db = tmp_path / "d.db"
    banco.preparar(db)
    evidencias.gravar(db, "DEM-001", "spike", "Esteira", Parecer(True, []), {"artefato": {"a": 1}}, AGORA)
    evidencias.gravar(db, "DEM-001", "spec", "Esteira", Parecer(False, ["plano ausente"]),
                      {"resposta": "x" * 30_000}, AGORA)
    evidencias.gravar(db, "DEM-002", "spike", "Esteira", Parecer(True, []), {}, AGORA)
    lidas = evidencias.da_demanda(db, "DEM-001")
    assert [(e["fase"], e["passa"], e["motivos"]) for e in lidas] == [("spike", True, []),
                                                                      ("spec", False, ["plano ausente"])]
    assert lidas[0]["dados"] == {"artefato": {"a": 1}} and lidas[0]["dono"] == "Esteira"
    cru = banco.conectar(db).execute("SELECT dados FROM evidencias WHERE fase = 'spec'").fetchone()[0]
    assert len(cru) <= evidencias.MAX_DADOS and json.loads(cru)["cortado"] is True


def test_taxa_por_dono(tmp_path):
    db = tmp_path / "d.db"
    banco.preparar(db)
    for passa, quando in ((True, AGORA), (False, AGORA), (True, AGORA - timedelta(days=40))):
        evidencias.gravar(db, "DEM-001", "spike", "Esteira", Parecer(passa, []), {}, quando)
    evidencias.gravar(db, "DEM-002", "spike", "Outro", Parecer(True, []), {}, AGORA)
    assert evidencias.taxa_por_dono(db, AGORA - timedelta(days=30)) == {"Esteira": (1, 2), "Outro": (1, 1)}


def test_pronto_para_o_proximo_dono_pede_5_fases_e_80_por_cento():
    assert evidencias.pronto_para_proximo(4, 5) and evidencias.pronto_para_proximo(5, 5)
    assert not evidencias.pronto_para_proximo(3, 5)  # 60%
    assert not evidencias.pronto_para_proximo(4, 4)  # menos de 5 fases
    assert not evidencias.pronto_para_proximo(0, 0)
