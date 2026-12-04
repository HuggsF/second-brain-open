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
