"""Artefatos (imagem e PDF) anexados a uma demanda: assinatura do conteúdo, limite, blob único e acesso por alvo."""
import json
import shutil
import sqlite3
from datetime import date
from pathlib import Path
from unittest import mock

import pytest
from starlette.testclient import TestClient

from config import settings
from core import artefatos, ficha, metadados
from core.acesso import Identidade
from core.demand_lifecycle import DemandLifecycleService
from core.geracao import ligacao

RAIZ = Path(__file__).resolve().parent.parent
MANTENEDOR = Identidade("mantenedor@exemplo.test", "mantenedor")
COLABORADORA = Identidade("pessoa@exemplo.test", "colaboradora")
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
PDF = b"%PDF-1.4\n" + b"x" * 32


@pytest.fixture
def painel(tmp_path, monkeypatch):
    from backend import painel_api
    monkeypatch.delenv("PAINEL_UDS", raising=False)
    fichas = tmp_path / "fichas"
    shutil.copytree(RAIZ / "fichas" / "_modelos", fichas / "_modelos")
    for slug in ("portal", "interno"):
        ficha.criar(fichas, slug, f"Projeto {slug}", "pequeno", date(2026, 11, 24))
    principal = fichas / "portal" / "ficha.md"
    principal.write_text(principal.read_text(encoding="utf-8").replace("---\n", "---\npapeis: [colaboradora]\n", 1),
                         encoding="utf-8")
    banco = tmp_path / "runtime" / "demands.db"
    trocas = [mock.patch.object(settings, "fichas_dir", fichas), mock.patch.object(settings, "demands_db", banco),
              mock.patch.object(settings, "artefatos_dir", tmp_path / "artefatos"),
              mock.patch.object(ligacao, "caminho_produtos", lambda perfil=None: tmp_path / "perfil" / "produtos.yaml")]
    for t in trocas:
        t.start()
    svc = DemandLifecycleService(banco)
    ids = {}
    for nome in ("portal", "interno"):
        d = svc.create_demand(f"Demanda {nome}", tags=None)
        ids[nome] = d.id
        with sqlite3.connect(banco) as conn:
            conn.execute("UPDATE demands SET classification = ? WHERE id = ?", (json.dumps({"projeto": nome}), d.id))

    def cliente(ident):
        return TestClient(painel_api.criar_app(web_dir=tmp_path / "web", identificador=lambda token: ident))

    yield cliente, ids, tmp_path
    for t in trocas:
        t.stop()


def _enviar(c, alvo, conteudo=PNG, nome="foto.png", tipo="demanda"):
    return c.post("/api/artefatos", files={"arquivo": (nome, conteudo, "application/octet-stream")},
                  data={"tipo": tipo, "alvo": alvo})


def test_detectar_mime():
    assert artefatos.detectar_mime(PNG) == "image/png"
    assert artefatos.detectar_mime(b"\xff\xd8\xff\xe0abc") == "image/jpeg"
    assert artefatos.detectar_mime(b"RIFF\x00\x00\x00\x00WEBPVP8 ") == "image/webp"
    assert artefatos.detectar_mime(PDF) == "application/pdf"
    assert artefatos.detectar_mime(b"<html>") is None


def test_png_aceito(painel):
    cliente, ids, tmp = painel
    r = _enviar(cliente(MANTENEDOR), ids["portal"])
    assert r.status_code == 201
    sha = r.json()["sha256"]
    assert (tmp / "artefatos" / sha[:2] / sha).is_file()
    meta = metadados.ler(tmp / "runtime" / "demands.db", "artefato", sha)
    assert meta["origem"]["tipo"] == "pessoa"


def test_html_com_extensao_png_415(painel):
    cliente, ids, tmp = painel
    r = _enviar(cliente(MANTENEDOR), ids["portal"], b"<html><script>1</script></html>", "x.png")
    assert r.status_code == 415
    assert not (tmp / "artefatos").exists() or not any((tmp / "artefatos").rglob("*"))


def test_pdf_acima_do_limite_413(painel):
    cliente, ids, tmp = painel
    grande = b"%PDF-" + b"0" * artefatos.MAX_ARTEFATO
    r = _enviar(cliente(MANTENEDOR), ids["portal"], grande, "g.pdf")
    assert r.status_code == 413
    assert not (tmp / "artefatos").exists() or not any((tmp / "artefatos").rglob("*"))


def test_mesmo_arquivo_dois_vinculos_um_blob(painel):
    cliente, ids, tmp = painel
    c = cliente(MANTENEDOR)
    a = _enviar(c, ids["portal"]).json()["sha256"]
    b = _enviar(c, ids["interno"], nome="outra.png").json()["sha256"]
    assert a == b
    assert len([p for p in (tmp / "artefatos").rglob("*") if p.is_file()]) == 1
    assert len(c.get("/api/artefatos", params={"tipo": "demanda", "alvo": ids["portal"]}).json()["artefatos"]) == 1
    assert len(c.get("/api/artefatos", params={"tipo": "demanda", "alvo": ids["interno"]}).json()["artefatos"]) == 1


def test_le_com_content_type_exato(painel):
    cliente, ids, _ = painel
    c = cliente(MANTENEDOR)
    sha = _enviar(c, ids["portal"], PDF, "../../rel ação.pdf").json()["sha256"]
    r = c.get(f"/api/artefatos/{sha}")
    assert r.status_code == 200 and r.content == PDF
    assert r.headers["content-type"] == "application/pdf"
    assert r.headers["content-disposition"].startswith("inline; filename*=UTF-8''")
    assert "rel%20a%C3%A7%C3%A3o.pdf" in r.headers["content-disposition"] and ".." not in r.headers["content-disposition"]
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["content-security-policy"] == "sandbox"


@pytest.mark.parametrize("sha", ["xyz", "..%2F..%2Fetc%2Fpasswd", "a" * 64, "A" * 64])
def test_sha_invalido_404(painel, sha):
    cliente, _, _ = painel
    assert cliente(MANTENEDOR).get(f"/api/artefatos/{sha}").status_code == 404


def test_colaboradora_nao_le_artefato_de_alvo_alheio_404(painel):
    cliente, ids, _ = painel
    sha = _enviar(cliente(MANTENEDOR), ids["interno"]).json()["sha256"]
    c = cliente(COLABORADORA)
    assert c.get(f"/api/artefatos/{sha}").status_code == 404
    assert c.get("/api/artefatos", params={"tipo": "demanda", "alvo": ids["interno"]}).status_code == 404
    assert _enviar(c, ids["interno"]).status_code == 404
    # no alvo que ela vê, anexa e lê
    ok = _enviar(c, ids["portal"])
    assert ok.status_code == 201 and c.get(f"/api/artefatos/{ok.json()['sha256']}").status_code == 200


def test_alvo_inexistente_e_chamado_404(painel):
    cliente, _, _ = painel
    c = cliente(MANTENEDOR)
    assert _enviar(c, "NAO-EXISTE").status_code == 404
    assert _enviar(c, "1", tipo="chamado").status_code == 404
    assert _enviar(c, "1", tipo="outro").status_code == 400


def test_alvo_normalizado_uma_vez(painel):
    cliente, ids, _ = painel
    c = cliente(MANTENEDOR)
    minusculo = f" {ids['portal'].lower()} "
    assert _enviar(c, minusculo).status_code == 201
    assert len(c.get("/api/artefatos", params={"tipo": "demanda", "alvo": ids["portal"]}).json()["artefatos"]) == 1
    assert len(c.get("/api/artefatos", params={"tipo": "demanda", "alvo": minusculo}).json()["artefatos"]) == 1


def test_nome_do_arquivo_e_do_vinculo(painel):
    cliente, ids, _ = painel
    sha = _enviar(cliente(MANTENEDOR), ids["interno"], nome="segredo-interno.png").json()["sha256"]
    col = cliente(COLABORADORA)
    assert _enviar(col, ids["portal"], nome="minha.png").status_code == 201
    lista = col.get("/api/artefatos", params={"tipo": "demanda", "alvo": ids["portal"]}).json()["artefatos"]
    assert [a["nome"] for a in lista] == ["minha.png"]
    r = col.get(f"/api/artefatos/{sha}")
    assert "minha.png" in r.headers["content-disposition"] and "segredo" not in r.headers["content-disposition"]


def test_nome_seguro_corta_contrabarra():
    assert artefatos._nome_seguro("C:\\x\\y\\foto.png") == "foto.png"
    assert artefatos._nome_seguro("a/b\\c.pdf") == "c.pdf"
