"""Servidor MCP do cérebro: toda chamada passa pelo broker e pela política central."""
import asyncio
import gc
import json
import sqlite3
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
            (settings, "demands_db", base / "demands.db"),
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
        self.assertEqual(asyncio.run(run()), {"buscar", "ler_nota", "propor_nota", "listar_propostas",
                                              "abrir_demanda", "estado_demanda"})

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

    def test_writer_pode_abrir_e_consultar_demanda(self):
        from core.policy import ToolClass, TOOL_CLASSES, decide
        self.assertEqual(TOOL_CLASSES["abrir_demanda"], ToolClass.WRITE_LOCAL)
        self.assertEqual(TOOL_CLASSES["estado_demanda"], ToolClass.READ)
        for ferramenta in ("abrir_demanda", "estado_demanda"):
            self.assertEqual(decide(self.module.IDENTIDADE, ferramenta, {}).decision.value, "APPROVE", ferramenta)

    def test_abrir_demanda_e_consultar(self):
        from core.demand_lifecycle import DemandLifecycleService
        aberta = self.call("abrir_demanda", {"titulo": "Painel lento", "descricao": "Demora 10 s."})
        self.assertEqual(aberta["verdict"], "APPROVE")
        self.assertTrue(aberta["ok"])
        d = DemandLifecycleService(settings.demands_db).get_demand(aberta["id"])
        self.assertEqual((d.source, d.phase.value, d.title), ("openbot", "intake", "Painel lento"))
        estado = self.call("estado_demanda", {"id": aberta["id"].lower()})
        self.assertEqual(estado["verdict"], "APPROVE")
        self.assertEqual({k: estado[k] for k in ("ok", "id", "titulo", "fase", "trilha", "artefatos", "ultima_decisao",
                                                 "bloqueada", "motivo_bloqueio")},
                         {"ok": True, "id": aberta["id"], "titulo": "Painel lento", "fase": "intake", "trilha": None,
                          "artefatos": [], "ultima_decisao": None, "bloqueada": False, "motivo_bloqueio": None})

    def test_estado_traz_trilha_decisao_e_bloqueio(self):
        from core.demand_lifecycle import DemandLifecycleService
        from core.nucleo import banco
        svc = DemandLifecycleService(settings.demands_db)
        banco.preparar(settings.demands_db)
        d = svc.create_demand("X", "y", source="manual")
        svc.update_artefact(d.id, "triagem", {"trilha": "leve"})
        c = banco.conectar(settings.demands_db)
        with c:
            c.execute("INSERT INTO decisoes_politica (demanda, quando, aprova, motivos) VALUES (?, ?, 0, ?)",
                      (d.id, "2026-12-03T12:00:00+00:00", json.dumps(["T3 = sim (integração ou automação)"])))
        c.close()
        estado = self.call("estado_demanda", {"id": d.id})
        self.assertEqual((estado["trilha"], estado["artefatos"]), ("leve", ["triagem"]))
        self.assertEqual(estado["ultima_decisao"], {"aprova": False, "motivos": ["T3 = sim (integração ou automação)"],
                                                    "quando": "2026-12-03T12:00:00+00:00"})
        self.assertFalse(estado["bloqueada"])
        c = banco.conectar(settings.demands_db)
        with c:
            c.execute("UPDATE demands SET phase = 'blocked', blocked_metadata = ? WHERE id = ?",
                      (json.dumps({"waiting_on": "acesso ao SAP"}), d.id))
        c.close()
        estado = self.call("estado_demanda", {"id": d.id})
        self.assertEqual((estado["fase"], estado["bloqueada"], estado["motivo_bloqueio"]),
                         ("blocked", True, "acesso ao SAP"))

    def test_abrir_demanda_recusa_titulo_e_descricao_fora_do_limite(self):
        for args in ({"titulo": "  ", "descricao": ""}, {"titulo": "x" * 121, "descricao": ""},
                     {"titulo": "ok", "descricao": "x" * 4001}):
            resultado = self.call("abrir_demanda", args)
            self.assertFalse(resultado["ok"], args)
            self.assertIn("erro", resultado)
        from core.demand_lifecycle import DemandLifecycleService
        self.assertEqual(DemandLifecycleService(settings.demands_db).list_demands(), [])

    def test_abrir_demanda_recusa_a_sexta_do_dia(self):
        from core.demand_lifecycle import DemandLifecycleService
        svc = DemandLifecycleService(settings.demands_db)
        svc.create_demand("de outra fonte", source="manual")
        antiga = svc.create_demand("de anteontem", source="openbot")
        c = sqlite3.connect(settings.demands_db)
        with c:
            c.execute("UPDATE demands SET created_at = '2020-01-01T12:00:00+00:00' WHERE id = ?", (antiga.id,))
        c.close()
        for i in range(5):
            self.assertTrue(self.call("abrir_demanda", {"titulo": f"d{i}", "descricao": ""})["ok"])
        sexta = self.call("abrir_demanda", {"titulo": "d5", "descricao": ""})
        self.assertFalse(sexta["ok"])
        self.assertIn("5 por dia", sexta["erro"])

    def test_estado_demanda_recusa_id_fora_do_formato_e_desconhecido(self):
        for id in ("../x", "DEM-1", "123", "DEM-001; drop"):
            resultado = self.call("estado_demanda", {"id": id})
            self.assertFalse(resultado["ok"], id)
            self.assertEqual(resultado["erro"], "id fora do formato DEM-NNN")
        self.assertEqual(self.call("estado_demanda", {"id": "DEM-999"})["erro"], "demanda DEM-999 não encontrada")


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
