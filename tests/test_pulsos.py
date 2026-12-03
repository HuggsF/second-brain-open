"""Pulsos, travas e vigia: um serviço que para de bater vira um aviso, uma vez, e outro quando volta."""
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from core import pulsos
from core.avisos import AvisoFalhou
from core.nucleo import banco

AGORA = datetime(2026, 12, 3, 17, 0, tzinfo=timezone.utc)  # 14:00 em Brasília
ESPERADOS = {"ponte": timedelta(minutes=3), "despachante": timedelta(minutes=3)}


@pytest.fixture
def db(tmp_path):
    d = tmp_path / "demands.db"
    banco.preparar(d)
    return d


def test_bater_grava_o_ultimo_pulso(db):
    pulsos.bater(db, "ponte", AGORA - timedelta(minutes=1))
    pulsos.bater(db, "ponte", AGORA)
    c = sqlite3.connect(db)
    assert c.execute("SELECT servico, em FROM pulsos").fetchall() == [("ponte", AGORA.isoformat(timespec="seconds"))]
    c.close()


def test_bater_e_trava_nunca_levantam(tmp_path):
    pasta = tmp_path / "nao-e-banco"
    pasta.mkdir()
    pulsos.bater(pasta, "ponte", AGORA)
    pulsos.registrar_trava(pasta, "ponte", AGORA, lenta=True)


def test_atrasados_ignora_quem_nunca_bateu(db):
    pulsos.bater(db, "ponte", AGORA - timedelta(minutes=2))
    pulsos.bater(db, "despachante", AGORA - timedelta(minutes=4))
    assert pulsos.atrasados(db, AGORA, ESPERADOS) == {"despachante": (AGORA - timedelta(minutes=4)).isoformat(
        timespec="seconds")}


def test_travas_somam_por_dia_de_brasilia(db):
    pulsos.registrar_trava(db, "ponte", AGORA, lenta=False)
    pulsos.registrar_trava(db, "nucleo", AGORA, lenta=True)
    pulsos.registrar_trava(db, "nucleo", AGORA, lenta=True)
    pulsos.registrar_trava(db, "ponte", datetime(2026, 12, 3, 2, 0, tzinfo=timezone.utc), lenta=False)  # 02/12 23h
    assert pulsos.resumo_travas(db, AGORA) == (1, 2)


def test_espera_curta_nao_conta(db):
    pulsos.anotar_espera(db, "nucleo", AGORA, 0.5)
    pulsos.anotar_espera(db, "nucleo", AGORA, 1.5)
    assert pulsos.resumo_travas(db, AGORA) == (0, 1)


def test_bloqueio_so_reconhece_locked():
    assert pulsos.bloqueio(sqlite3.OperationalError("database is locked"))
    assert not pulsos.bloqueio(sqlite3.OperationalError("no such table: x"))
    assert not pulsos.bloqueio(ValueError("locked"))


def test_vigia_avisa_uma_vez_e_avisa_a_volta(db):
    enviadas = []
    pulsos.bater(db, "despachante", AGORA - timedelta(minutes=4))
    pulsos.bater(db, "ponte", AGORA)
    assert pulsos.vigiar(db, AGORA, enviadas.append, ESPERADOS) == enviadas == [
        "⚠️ despachante sem sinal desde 13:56. Confira: systemctl status huggsos-despachante"]
    pulsos.bater(db, "ponte", AGORA + timedelta(minutes=5))
    pulsos.vigiar(db, AGORA + timedelta(minutes=5), enviadas.append, ESPERADOS)
    assert len(enviadas) == 1  # continua atrasado: não repete
    pulsos.bater(db, "despachante", AGORA + timedelta(minutes=9))
    pulsos.bater(db, "ponte", AGORA + timedelta(minutes=9))
    pulsos.vigiar(db, AGORA + timedelta(minutes=10), enviadas.append, ESPERADOS)
    assert enviadas[1:] == ["✅ despachante voltou."]


def test_vigia_tenta_de_novo_se_o_telegram_falhar(db):
    pulsos.bater(db, "despachante", AGORA - timedelta(minutes=4))

    def falha(texto):
        raise AvisoFalhou("fora")

    with pytest.raises(AvisoFalhou):
        pulsos.vigiar(db, AGORA, falha, ESPERADOS)
    enviadas = []
    pulsos.vigiar(db, AGORA, enviadas.append, ESPERADOS)
    assert len(enviadas) == 1
