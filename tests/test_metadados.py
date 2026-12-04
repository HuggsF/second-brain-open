"""Metadados enriquecidos: bloco separado do núcleo, que o motor nunca lê."""
import re
import sqlite3
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from starlette.testclient import TestClient

from config import settings
from core import inbox, metadados, recorrencia
from core.demand_lifecycle import DemandLifecycleService

RAIZ = Path(__file__).resolve().parent.parent
AGORA = datetime(2026, 12, 2, 18, 30, tzinfo=timezone.utc)
HASH = "a" * 64
META = {"origem": {"tipo": "skill", "nome": "resumo", "lote": "L1"},
        "conteudo": [{"modalidade": "imagem", "ref": f"artefato:{HASH}", "mime": "image/png", "legenda": "foto"}],
        "rotulos": ["teste"]}


class MetadadosTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.db = self.base / "demands.db"

    def test_grava_e_le(self):
        metadados.gravar(self.db, "demanda", "D-1", META, AGORA)
        self.assertEqual(metadados.ler(self.db, "demanda", "D-1"), META)
        self.assertIsNone(metadados.ler(self.db, "demanda", "D-2"))
        self.assertEqual(metadados.ler_varios(self.db, "demanda", ["D-1", "D-2"]), {"D-1": META})

    def test_le_banco_inexistente(self):
        self.assertIsNone(metadados.ler(self.base / "nada.db", "demanda", "D-1"))

    def test_recusa_modalidade_desconhecida(self):
        ruim = {"origem": META["origem"], "conteudo": [{**META["conteudo"][0], "modalidade": "holograma"}]}
        with self.assertRaises(ValueError):
            metadados.gravar(self.db, "demanda", "D-1", ruim, AGORA)

    def test_recusa_ref_fora_do_padrao(self):
        for ref in ("artefato:xyz", "http://exemplo.test/a.png", "/etc/passwd"):
            ruim = {"origem": META["origem"], "conteudo": [{**META["conteudo"][0], "ref": ref}]}
            with self.assertRaises(ValueError):
                metadados.gravar(self.db, "demanda", "D-1", ruim, AGORA)

    def test_recusa_entidade_e_campo_extra(self):
        with self.assertRaises(ValueError):
            metadados.gravar(self.db, "coisa", "x", META, AGORA)
        with self.assertRaises(ValueError):
            metadados.gravar(self.db, "demanda", "D-1", {**META, "extra": 1}, AGORA)

    def test_sobrescreve_mesma_entidade(self):
        metadados.gravar(self.db, "nota", "a.md", META, AGORA)
        novo = {"origem": {"tipo": "pessoa", "nome": "mantenedor"}}
        metadados.gravar(self.db, "nota", "a.md", novo, AGORA)
        self.assertEqual(metadados.ler(self.db, "nota", "a.md"), novo)

    def test_portao_nao_importa_metadados(self):
        uso = re.compile(r"core\.metadados|import\s+metadados|from\s+core\s+import\s+.*metadados")
        for nome in ("portoes", "politica", "orquestrador", "demand_lifecycle"):
            texto = (RAIZ / "core" / f"{nome}.py").read_text(encoding="utf-8")
            self.assertIsNone(uso.search(texto), nome)


class RespostasTests(unittest.TestCase):
    def setUp(self):
        from backend import painel_api
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.vault = self.base / "vault"
        self.vault.mkdir()
        self.banco = self.base / "demands.db"
        for nome, valor in (("vault_dir", self.vault), ("demands_db", self.banco)):
            troca = mock.patch.object(settings, nome, valor)
            troca.start()
            self.addCleanup(troca.stop)
        self.svc = DemandLifecycleService(self.banco)
        self.d = self.svc.create_demand("Demanda fictícia")
        self.client = TestClient(painel_api.criar_app(web_dir=self.base / "web"))

    def test_resposta_da_demanda_tem_meta(self):
        self.assertIsNone(self.client.get(f"/api/demandas/{self.d.id}").json()["meta"])
        metadados.gravar(self.banco, "demanda", self.d.id, META, AGORA)
        self.assertEqual(self.client.get(f"/api/demandas/{self.d.id}").json()["meta"], META)

    def test_proposta_do_coletor_tem_origem(self):
        from core import coletores
        coletores.guardar(self.banco, [("telegram", f"i{d}", f"2026-12-0{d}T12:00:00+00:00", "painel-fantasia avanca")
                                       for d in (1, 2, 3)], AGORA)
        criados = recorrencia.detectar(self.banco, self.vault, AGORA)
        self.assertTrue(criados)
        rel = criados[0].relative_to(self.vault).as_posix()
        dados = self.client.get("/api/nota", params={"caminho": rel}).json()
        self.assertEqual(dados["meta"]["origem"], {"tipo": "coletor", "nome": "recorrencia"})

    def test_meta_que_falha_nao_derruba_a_proposta(self):
        with mock.patch.object(metadados, "gravar", side_effect=sqlite3.OperationalError("locked")):
            caminho = inbox.propor(self.vault, "coletor", "Ideia", "Texto.", agora=AGORA,
                                   meta={"origem": {"tipo": "coletor", "nome": "x"}}, db=self.banco)
        self.assertTrue(caminho.is_file())
        with self.assertRaises(inbox.PropostaRecusada):
            inbox.propor(self.vault, "coletor", "Outra", "Texto.", agora=AGORA, meta={"origem": {}}, db=self.banco)

    def test_lista_le_metadados_uma_vez(self):
        for n in range(3):
            self.svc.create_demand(f"Outra {n}")
        with mock.patch.object(metadados, "ler", side_effect=AssertionError("N+1")),                 mock.patch.object(metadados, "ler_varios", wraps=metadados.ler_varios) as varios:
            r = self.client.get("/api/demandas")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(varios.call_count, 1)
