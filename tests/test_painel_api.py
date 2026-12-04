"""API do painel HuggsOS: lê o estado do vault e aprova ou recusa propostas."""
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from starlette.testclient import TestClient

from config import settings
from core import inbox

AGORA = datetime(2026, 12, 2, 18, 30, tzinfo=timezone.utc)
JSON = {"Content-Type": "application/json"}


class PainelApiTests(unittest.TestCase):
    def setUp(self):
        from backend import painel_api
        self.api = painel_api
        self._tmp = tempfile.TemporaryDirectory()
        base = Path(self._tmp.name)
        self.vault = base / "vault"
        (self.vault / "daily").mkdir(parents=True)
        (self.vault / "daily" / "2026-12-02.md").write_text(
            "---\ntype: daily\nstatus: ativo\ndate: 2026-12-02\n---\n# Dia\nDecidi o HuggsOS.\n", encoding="utf-8")
        (base / "fora.md").write_text("segredo", encoding="utf-8")
        self.proposta = inbox.propor(self.vault, "openbot", "Ideia", "Texto da ideia.", agora=AGORA)
        self.rel = self.proposta.relative_to(self.vault).as_posix()
        self.web = base / "web"
        self.web.mkdir()
        (self.web / "index.html").write_text("<!doctype html><title>HuggsOS</title>", encoding="utf-8")
        for target, attr, value in ((settings, "vault_dir", self.vault),):
            patcher = mock.patch.object(target, attr, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.sync = mock.patch.object(painel_api, "sincronizar_indice")
        self.sync_mock = self.sync.start()
        self.addCleanup(self.sync.stop)
        self.client = TestClient(painel_api.criar_app(web_dir=self.web))

    def tearDown(self):
        self._tmp.cleanup()

    def test_estado_conta_notas_e_propostas(self):
        dados = self.client.get("/api/estado").json()
        self.assertEqual(dados["notas"], 1)
        self.assertEqual(dados["propostas"], 1)
        self.assertEqual(dados["destinos"], list(inbox.DESTINOS))

    def test_lista_propostas(self):
        dados = self.client.get("/api/propostas").json()
        self.assertEqual([p["titulo"] for p in dados["propostas"]], ["Ideia"])

    def test_le_nota_dentro_do_vault(self):
        dados = self.client.get("/api/nota", params={"caminho": "daily/2026-12-02.md"}).json()
        self.assertEqual(dados["frente"]["type"], "daily")
        self.assertIn("Decidi o HuggsOS.", dados["corpo"])

    def test_nota_fora_do_vault_da_404(self):
        for caminho in ("../fora.md", "/etc/passwd", "nao-existe.md"):
            resposta = self.client.get("/api/nota", params={"caminho": caminho})
            self.assertEqual(resposta.status_code, 404, caminho)

    def test_recentes_ignora_a_caixa_de_entrada(self):
        dados = self.client.get("/api/recentes").json()
        self.assertEqual([n["caminho"] for n in dados["notas"]], ["daily/2026-12-02.md"])

    def test_aprovar_move_e_ressincroniza(self):
        resposta = self.client.post("/api/propostas/aprovar", json={"caminho": self.rel, "destino": "decisoes"})
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(resposta.json()["caminho"], "decisoes/2026-12-02-ideia.md")
        self.assertTrue((self.vault / "decisoes" / "2026-12-02-ideia.md").exists())
        self.sync_mock.assert_called_once()

    def test_aprovar_e_recusar_gravam_quem_no_frontmatter(self):
        import yaml
        quem = "painel:mantenedor:local@exemplo.test"
        r = self.client.post("/api/propostas/aprovar", json={"caminho": self.rel, "destino": "decisoes"})
        bloco = (self.vault / r.json()["caminho"]).read_text(encoding="utf-8").split("---", 2)[1]
        self.assertEqual(yaml.safe_load(bloco)["aprovado_por"], quem)
        outra = inbox.propor(self.vault, "openbot", "Outra", "Texto.", agora=AGORA)
        r = self.client.post("/api/propostas/recusar", json={"caminho": outra.relative_to(self.vault).as_posix()})
        bloco = (self.vault / r.json()["caminho"]).read_text(encoding="utf-8").split("---", 2)[1]
        self.assertEqual(yaml.safe_load(bloco)["recusado_por"], quem)

    def test_recusar_move_para_recusadas(self):
        resposta = self.client.post("/api/propostas/recusar", json={"caminho": self.rel})
        self.assertEqual(resposta.status_code, 200)
        self.assertTrue(resposta.json()["caminho"].startswith("inbox/_recusadas/"))

    def test_aprovacao_invalida_da_400_sem_mexer_no_vault(self):
        resposta = self.client.post("/api/propostas/aprovar", json={"caminho": "daily/2026-12-02.md", "destino": "notas"})
        self.assertEqual(resposta.status_code, 400)
        self.assertTrue((self.vault / "daily" / "2026-12-02.md").exists())
        resposta = self.client.post("/api/propostas/aprovar", json={"caminho": self.rel, "destino": "../x"})
        self.assertEqual(resposta.status_code, 400)
        self.assertTrue(self.proposta.exists())
        self.sync_mock.assert_not_called()

    def test_post_sem_json_e_recusado(self):
        resposta = self.client.post("/api/propostas/recusar", data={"caminho": self.rel})
        self.assertEqual(resposta.status_code, 415)
        self.assertTrue(self.proposta.exists())

    def test_busca_devolve_fontes(self):
        falso = {"sources": [{"file_path": "daily/2026-12-02.md", "doc_title": "Dia",
                              "content": "# Dia ## Introdução\n- Decidi o\n  HuggsOS", "score": 1.5}]}
        with mock.patch.object(self.api, "_buscar", return_value=falso):
            dados = self.client.get("/api/busca", params={"q": "HuggsOS"}).json()
        self.assertEqual(dados["fontes"][0]["caminho"], "daily/2026-12-02.md")
        self.assertEqual(dados["fontes"][0]["trecho"], "Dia Introdução Decidi o HuggsOS")

    def test_busca_sem_pergunta_da_400(self):
        self.assertEqual(self.client.get("/api/busca").status_code, 400)

    def test_serve_o_front_e_cai_no_index_em_rota_desconhecida(self):
        self.assertIn("HuggsOS", self.client.get("/").text)
        self.assertIn("HuggsOS", self.client.get("/propostas").text)

    def test_cabecalhos_de_seguranca(self):
        resposta = self.client.get("/api/estado")
        self.assertEqual(resposta.headers["x-frame-options"], "DENY")
        self.assertEqual(resposta.headers["cache-control"], "no-store")


if __name__ == "__main__":
    unittest.main()
