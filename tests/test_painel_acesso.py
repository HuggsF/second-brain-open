"""Identidade pelo Cloudflare Access: JWT verificado no backend, papel vindo do mapa."""
import json
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm
from starlette.testclient import TestClient

from core.acesso import AcessoNegado, ChavesAccess, Identidade, identificar, ler_mapa

AGORA = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)
AUD = "aud-de-teste"
EMAIL = "pessoa@exemplo.test"
MAPA = {EMAIL: "colaboradora"}
KID = "kid-teste"
_CHAVE = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def _chaves() -> ChavesAccess:
    jwk = json.loads(RSAAlgorithm.to_jwk(_CHAVE.public_key()))
    jwk["kid"] = KID
    return ChavesAccess(buscar=lambda: {"keys": [jwk]})


def _token(**mudar) -> str:
    dados = {"email": EMAIL, "aud": [AUD], "exp": AGORA + timedelta(minutes=5), "iat": AGORA}
    dados.update(mudar)
    return jwt.encode(dados, _CHAVE, algorithm="RS256", headers={"kid": KID})


def _identificar(token, mapa=MAPA):
    return identificar(token, chaves=_chaves(), audiencia=AUD, mapa=mapa, agora=AGORA)


def test_sem_token_recusa_401():
    with pytest.raises(AcessoNegado) as e:
        _identificar(None)
    assert e.value.status == 401


def test_token_vencido_recusa_401():
    with pytest.raises(AcessoNegado) as e:
        _identificar(_token(exp=AGORA - timedelta(seconds=1)))
    assert e.value.status == 401


def test_audiencia_errada_recusa_401():
    with pytest.raises(AcessoNegado) as e:
        _identificar(_token(aud=["outra"]))
    assert e.value.status == 401


def test_email_fora_do_mapa_recusa_403():
    with pytest.raises(AcessoNegado) as e:
        _identificar(_token(email="intruso@exemplo.test"))
    assert e.value.status == 403


def test_token_valido_vira_identidade():
    assert _identificar(_token()) == Identidade("pessoa@exemplo.test", "colaboradora")


def test_ler_mapa_recusa_papel_desconhecido():
    with tempfile.TemporaryDirectory() as d:
        arq = Path(d) / "papeis.yaml"
        arq.write_text("a@exemplo.test: mantenedor\nb@exemplo.test: colaboradora\n", encoding="utf-8")
        assert ler_mapa(arq) == {"a@exemplo.test": "mantenedor", "b@exemplo.test": "colaboradora"}
        arq.write_text("a@exemplo.test: chefe\n", encoding="utf-8")
        with pytest.raises(ValueError):
            ler_mapa(arq)


# -- app ---------------------------------------------------------------------------------------------------

@pytest.fixture
def app_cliente(tmp_path, monkeypatch):
    from backend import painel_api
    monkeypatch.delenv("HUGGSOS_ACESSO_LOCAL", raising=False)
    monkeypatch.delenv("PAINEL_UDS", raising=False)
    (tmp_path / "index.html").write_text("<!doctype html><title>x</title>", encoding="utf-8")
    ident = lambda token: _identificar(token)  # noqa: E731
    return TestClient(painel_api.criar_app(web_dir=tmp_path, identificador=ident))


def test_rota_api_sem_identidade_recusa(app_cliente):
    r = app_cliente.get("/api/estado")
    assert r.status_code == 401


def test_rota_api_com_token_valido_passa_a_identidade(app_cliente):
    r = app_cliente.get("/api/eu", headers={"Cf-Access-Jwt-Assertion": _token()})
    assert r.status_code == 200 and r.json() == {"email": EMAIL, "papel": "colaboradora"}


def test_front_estatico_nao_exige_token(app_cliente):
    r = app_cliente.get("/")
    assert r.status_code == 200 and "<title>x</title>" in r.text


def test_modo_local_so_vale_fora_do_socket(tmp_path, monkeypatch):
    from backend import painel_api
    (tmp_path / "index.html").write_text("x", encoding="utf-8")
    monkeypatch.setenv("HUGGSOS_ACESSO_LOCAL", "mantenedor")
    monkeypatch.delenv("PAINEL_UDS", raising=False)
    cliente = TestClient(painel_api.criar_app(web_dir=tmp_path))
    assert cliente.get("/api/eu").json()["papel"] == "mantenedor"
    monkeypatch.setenv("PAINEL_UDS", "/tmp/painel.sock")
    assert cliente.get("/api/eu").status_code == 401


# -- chaves: falha de busca, kid desconhecido, algoritmo ---------------------------------------------------

def _jwk() -> dict:
    jwk = json.loads(RSAAlgorithm.to_jwk(_CHAVE.public_key()))
    jwk["kid"] = KID
    return jwk


def test_kid_desconhecido_busca_no_maximo_uma_vez_por_minuto():
    t = [0.0]
    buscas = []
    chaves = ChavesAccess(buscar=lambda: buscas.append(1) or {"keys": [_jwk()]}, relogio=lambda: t[0])
    for _ in range(5):
        with pytest.raises(AcessoNegado) as e:
            chaves.chave("outro")
        assert e.value.status == 401
    assert len(buscas) == 1
    t[0] = 61
    with pytest.raises(AcessoNegado):
        chaves.chave("outro")
    assert len(buscas) == 2


def test_falha_na_busca_vira_503_e_mantem_a_ultima_boa():
    t = [0.0]
    estado = {"falha": False}

    def buscar():
        if estado["falha"]:
            raise OSError("fora do ar")
        return {"keys": [_jwk()]}

    chaves = ChavesAccess(buscar=buscar, ttl=10, relogio=lambda: t[0])
    chaves.chave(KID)
    estado["falha"] = True
    t[0] = 100  # TTL vencido e busca falhando: segue com a última boa
    assert chaves.chave(KID) is not None
    with pytest.raises(AcessoNegado) as e:
        ChavesAccess(buscar=buscar).chave(KID)  # nunca carregou
    assert e.value.status == 503


@pytest.mark.parametrize("resposta", [{}, {"keys": [{"x": 1}]}, "lixo"])
def test_resposta_de_chaves_invalida_vira_503(resposta):
    with pytest.raises(AcessoNegado) as e:
        ChavesAccess(buscar=lambda: resposta).chave(KID)
    assert e.value.status == 503


def test_kid_que_nao_e_texto_recusa_401():
    chaves = _chaves()
    for kid in (["a"], None, 7):
        with pytest.raises(AcessoNegado) as e:
            chaves.chave(kid)
        assert e.value.status == 401


def test_algoritmo_hs256_e_none_recusados_401():
    for alg, chave in (("HS256", "segredo-de-teste-com-32-bytes-ou-mais!"), ("none", None)):
        tok = jwt.encode({"email": EMAIL, "aud": [AUD], "exp": AGORA + timedelta(minutes=5)}, chave, algorithm=alg,
                         headers={"kid": KID})
        with pytest.raises(AcessoNegado) as e:
            _identificar(tok)
        assert e.value.status == 401


# -- autoria vem da identidade -----------------------------------------------------------------------------

@pytest.fixture
def painel_com_demanda(tmp_path, monkeypatch):
    from unittest import mock

    from backend import painel_api
    from config import settings
    from core.demand_lifecycle import DemandLifecycleService
    monkeypatch.delenv("HUGGSOS_ACESSO_LOCAL", raising=False)
    monkeypatch.delenv("PAINEL_UDS", raising=False)
    import json
    import sqlite3
    banco = tmp_path / "runtime" / "demands.db"
    fichas = tmp_path / "fichas"
    (fichas / "portal").mkdir(parents=True)  # projeto que a colaboradora vê
    (fichas / "portal" / "ficha.md").write_text("---\nslug: portal\npapeis: [colaboradora]\n---\n", encoding="utf-8")
    with mock.patch.object(settings, "demands_db", banco), mock.patch.object(settings, "fichas_dir", fichas):
        svc = DemandLifecycleService(banco)
        demanda = svc.create_demand("Coletor fictício", tags=None)
        with sqlite3.connect(banco) as conn:
            conn.execute("UPDATE demands SET classification = ? WHERE id = ?",
                         (json.dumps({"projeto": "portal"}), demanda.id))
        ident = lambda token: Identidade(EMAIL, "colaboradora")  # noqa: E731
        yield TestClient(painel_api.criar_app(web_dir=tmp_path, identificador=ident)), svc, demanda.id


def test_transicao_grava_ator_da_identidade(painel_com_demanda):
    cliente, svc, did = painel_com_demanda
    r = cliente.post(f"/api/demandas/{did}/cancelar", json={"motivo": "esperando resposta"})
    assert r.status_code == 200, r.text
    assert svc.get_demand(did).agent_history[-1]["agent_id"] == "painel:colaboradora:pessoa@exemplo.test"


def test_corpo_nao_escolhe_ator(painel_com_demanda):
    cliente, svc, did = painel_com_demanda
    r = cliente.post(f"/api/demandas/{did}/cancelar", json={"motivo": "x", "ator": "painel:mantenedor:outra@exemplo.test"})
    assert r.status_code == 200, r.text
    assert svc.get_demand(did).agent_history[-1]["agent_id"] == "painel:colaboradora:pessoa@exemplo.test"


def test_troca_das_chaves_no_meio_da_leitura_nao_vira_500():
    """Outra requisição troca o dicionário entre a checagem do `kid` e a leitura: nada de KeyError (500)."""
    t = [0.0]
    chaves = ChavesAccess(buscar=lambda: {"keys": [_jwk()]}, ttl=10, intervalo_busca=60, relogio=lambda: t[0])
    chaves.chave(KID)

    class TrocaAoConsultar(dict):
        def __contains__(self, kid):
            chaves._chaves = {}  # a atualização concorrente chega agora
            return super().__contains__(kid)

    chaves._chaves = TrocaAoConsultar(chaves._chaves)
    t[0] = 20  # TTL vencido, mas ainda dentro do intervalo entre buscas: não tenta de novo
    assert chaves.chave(KID) is not None
