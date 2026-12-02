"""Servidor MCP do cérebro: toda chamada passa pelo broker e pela política central."""
import asyncio
import gc
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastmcp import Client

from config import settings
from core import events, tools, tracing


class CerebroMcpTests(unittest.TestCase):
    def setUp(self):
        import mcp_servers.cerebro_mcp as module
        self.module = module
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(gc.collect)
        base = Path(self.tmp.name)
        self.vault = base / "vault"
        (self.vault / "daily").mkdir(parents=True)
        (self.vault / "daily" / "2026-12-02.md").write_text("# Dia\nDecidi usar o HuggsOS.\n", encoding="utf-8")
        (base / "fora.md").write_text("segredo", encoding="utf-8")
        self.trace_log = base / "trace-log.jsonl"
        for target, attr, value in (
            (settings, "vault_dir", self.vault),
            (events, "EVENTS_LOG", base / "events.jsonl"),
            (tracing, "TRACE_LOG", self.trace_log),
        ):
            patcher = mock.patch.object(target, attr, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def call(self, tool, args):
        async def run():
            async with Client(self.module.mcp) as client:
                return await client.call_tool(tool, args)
        return asyncio.run(run()).data

    def _registros_do_broker(self):
        if not self.trace_log.exists():
            return []
        linhas = [json.loads(l) for l in self.trace_log.read_text(encoding="utf-8").splitlines() if l.strip()]
        return [r for r in linhas if r.get("server") == "broker"]

    def test_lista_as_quatro_ferramentas(self):
        async def run():
            async with Client(self.module.mcp) as client:
                return {t.name for t in await client.list_tools()}
        self.assertEqual(asyncio.run(run()), {"buscar", "ler_nota", "propor_nota", "listar_propostas"})

    def test_toda_ferramenta_aceita_task_id_opcional(self):
        async def run():
            async with Client(self.module.mcp) as client:
                return await client.list_tools()
        for ferramenta in asyncio.run(run()):
            props = ferramenta.input_schema.get("properties", {})
            self.assertIn("task_id", props, ferramenta.name)
            self.assertNotIn("task_id", ferramenta.input_schema.get("required", []), ferramenta.name)

    def test_buscar_passa_pelo_broker(self):
        async def falsa(query, category=None):
            return {"tool": "search_knowledge_base", "query": query, "total": 0, "sources": []}
        with mock.patch.dict(tools.IMPLEMENTATIONS, {"search_knowledge_base": falsa}):
            resultado = self.call("buscar", {"pergunta": "painel", "task_id": "t-1"})
        self.assertEqual(resultado["verdict"], "APPROVE")
        self.assertEqual(resultado["query"], "painel")
        registro = self._registros_do_broker()[-1]
        self.assertEqual(registro["tool"], "search_knowledge_base")
        self.assertEqual(registro["caller"], self.module.IDENTIDADE)

    def test_ler_nota_dentro_do_vault(self):
        resultado = self.call("ler_nota", {"caminho": "daily/2026-12-02.md"})
        self.assertTrue(resultado["found"])
        self.assertIn("HuggsOS", resultado["excerpt"])

    def test_ler_nota_fora_do_vault_e_recusado(self):
        resultado = self.call("ler_nota", {"caminho": "../fora.md"})
        self.assertFalse(resultado["found"])
        self.assertNotIn("excerpt", resultado)

    def test_propor_nota_grava_na_caixa_de_entrada(self):
        resultado = self.call("propor_nota", {"origem": "openbot", "titulo": "Ideia", "corpo": "Texto."})
        self.assertEqual(resultado["verdict"], "APPROVE")
        self.assertTrue(resultado["ok"])
        self.assertTrue(resultado["caminho"].startswith("inbox/openbot/"))
        self.assertTrue((self.vault / resultado["caminho"]).is_file())

    def test_propor_nota_com_origem_invalida_e_recusada_sem_gravar(self):
        resultado = self.call("propor_nota", {"origem": "../daily", "titulo": "x", "corpo": "y"})
        self.assertFalse(resultado["ok"])
        self.assertEqual(resultado["erro"], "origem inválida")
        self.assertEqual(sorted(p.name for p in self.vault.rglob("*.md")), ["2026-12-02.md"])

    def test_corpo_da_proposta_nao_vai_para_o_rastro(self):
        self.call("propor_nota", {"origem": "openbot", "titulo": "Ideia", "corpo": "conteúdo-privado-123"})
        self.assertNotIn("conteúdo-privado-123", self.trace_log.read_text(encoding="utf-8"))

    def test_listar_propostas(self):
        self.call("propor_nota", {"origem": "openbot", "titulo": "Ideia", "corpo": "Texto."})
        resultado = self.call("listar_propostas", {})
        self.assertEqual(resultado["total"], 1)
        self.assertEqual(resultado["propostas"][0]["titulo"], "Ideia")

    def test_ferramenta_fora_do_papel_e_recusada_pela_politica(self):
        from core import broker
        resultado = asyncio.run(broker.call(self.module.IDENTIDADE, "run_safe_command", {"command": "uptime"}))
        self.assertTrue(resultado["refused"])
        self.assertEqual(resultado["verdict"], "DENY")


if __name__ == "__main__":
    unittest.main()


class EnderecoHttpTests(unittest.TestCase):
    """Modo HTTP (CEREBRO_HTTP=host:porta): só em loopback."""

    def setUp(self):
        import mcp_servers.cerebro_mcp as module
        self.module = module

    def test_aceita_loopback(self):
        self.assertEqual(self.module.endereco_http("127.0.0.1:8765"), ("127.0.0.1", 8765))
        self.assertEqual(self.module.endereco_http("localhost:9000"), ("localhost", 9000))
        self.assertEqual(self.module.endereco_http("[::1]:8765"), ("::1", 8765))

    def test_recusa_endereco_que_nao_e_loopback(self):
        for valor in ("0.0.0.0:8765", "203.0.113.10:8765", ":8765", "[::]:8765"):
            with self.assertRaises(ValueError, msg=valor):
                self.module.endereco_http(valor)

    def test_recusa_porta_invalida(self):
        for valor in ("127.0.0.1", "127.0.0.1:0", "127.0.0.1:70000", "127.0.0.1:abc"):
            with self.assertRaises(ValueError, msg=valor):
                self.module.endereco_http(valor)
