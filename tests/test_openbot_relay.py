"""Relay do OpenBot contra uma API falsa em loopback: manda, espera a entrega e devolve a resposta; erro sem token."""
import importlib.util
import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

_spec = importlib.util.spec_from_file_location("openbot_relay", Path(__file__).parents[1] / "scripts" / "openbot_relay.py")
relay = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(relay)

TOKEN = "segredo-do-openbot"


class Falso(BaseHTTPRequestHandler):
    estado = {}

    def log_message(self, *a):
        pass

    def _json(self, codigo, corpo):
        dados = json.dumps(corpo).encode()
        self.send_response(codigo)
        self.send_header("content-length", str(len(dados)))
        self.end_headers()
        self.wfile.write(dados)

    def do_GET(self):
        e = self.estado
        if self.headers.get("authorization") != f"Bearer {TOKEN}":
            return self._json(401, {"error": "token"})
        if self.path == "/v1/agents":
            return self._json(200, e["agentes"])
        if self.path.endswith("/pending"):
            return self._json(200, e.get("pendente", {"prompts": [], "approvals": [], "browserTakeovers": []}))
        if "/deliveries/" in self.path:
            fim = "resposta" in e
            return self._json(200, {"id": "d1", "status": "completed" if fim else "running",
                                    "answer": e.get("resposta")})
        self._json(404, {})

    def do_POST(self):
        corpo = json.loads(self.rfile.read(int(self.headers["content-length"])))
        self.estado.setdefault("mensagens", []).append((self.path, corpo))
        self._json(200, {"messageId": "m1", "deliveries": [{"id": "d1", "recipientAgentId": self.path.split("/")[3],
                                                               "status": "queued"}]})


class RelayTests(unittest.TestCase):
    def setUp(self):
        Falso.estado = {"agentes": [{"id": "a1", "name": "Huggs"}]}
        srv = ThreadingHTTPServer(("127.0.0.1", 0), Falso)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.shutdown)
        pasta = Path(tempfile.mkdtemp())
        (pasta / "url").write_text(f"http://127.0.0.1:{srv.server_address[1]}\n")
        (pasta / "token").write_text(TOKEN)
        troca = mock.patch.object(relay, "AUTOMACAO", pasta)
        troca.start()
        self.addCleanup(troca.stop)

    def test_enviar_devolve_a_entrega(self):
        self.assertEqual(relay.atender({"op": "enviar", "texto": "que horas?", "id": "tg-42-7"}),
                         {"ok": True, "entrega": "d1"})
        ((caminho, corpo),) = Falso.estado["mensagens"]
        self.assertEqual(caminho, "/v1/agents/a1/messages")
        self.assertEqual(corpo, {"text": "que horas?", "clientMessageId": "tg-42-7"})

    def test_consultar_ate_completar_e_mascarar_token(self):
        self.assertEqual(relay.atender({"op": "consultar", "entrega": "d1"}),
                         {"ok": True, "status": "running", "resposta": None, "espera_pessoa": False})
        Falso.estado["resposta"] = f"Às 3h. token={TOKEN}"
        r = relay.atender({"op": "consultar", "entrega": "d1"})
        self.assertEqual((r["status"], r["resposta"]), ("completed", "Às 3h. token=[token]"))

    def test_espera_pessoa_so_informa(self):
        Falso.estado["pendente"] = {"prompts": [], "approvals": [{"id": "x"}], "browserTakeovers": []}
        r = relay.atender({"op": "consultar", "entrega": "d1"})
        self.assertEqual((r["status"], r["espera_pessoa"]), ("running", True))

    def test_pedido_ruim_e_varios_agentes(self):
        for ruim in ({"op": "enviar", "texto": "", "id": "tg-1"}, {"op": "enviar", "texto": "oi", "id": "../x"},
                     ["oi"], {"op": "enviar", "texto": "x" * 9000, "id": "tg-1"}, {"op": "consultar", "entrega": "../a"},
                     {"op": "apagar"}):
            with self.assertRaises(relay.Recusa):
                relay.atender(ruim)
        Falso.estado["agentes"].append({"id": "a2", "name": "Outro"})
        with self.assertRaisesRegex(relay.Recusa, "2 agentes"):
            relay.atender({"op": "enviar", "texto": "oi", "id": "tg-42-3"})
        with mock.patch.object(relay, "AGENTE", "huggs"):
            self.assertTrue(relay.atender({"op": "enviar", "texto": "oi", "id": "tg-42-3"})["ok"])

    def test_agente_escolhido_pelo_nome_e_id_de_fase(self):
        Falso.estado["agentes"] = [{"id": "a1", "name": "Huggs"}, {"id": "a2", "name": "Esteira"}]
        r = relay.atender({"op": "enviar", "texto": "fase", "id": "fase-DEM-001-spike-1", "agente": "esteira"})
        self.assertEqual(r, {"ok": True, "entrega": "d1"})
        self.assertEqual(Falso.estado["mensagens"][-1][0], "/v1/agents/a2/messages")
        with mock.patch.object(relay, "AGENTE", "huggs"):  # o campo vale mais que o agente padrão do relay
            relay.atender({"op": "consultar", "entrega": "d1", "agente": "ESTEIRA"})
        for nome in ("Ninguem", "", 7):
            with self.assertRaises(relay.Recusa):
                relay.atender({"op": "consultar", "entrega": "d1", "agente": nome})
        Falso.estado["agentes"].append({"id": "a3", "name": "esteira"})
        with self.assertRaisesRegex(relay.Recusa, "2 agentes"):
            relay.atender({"op": "enviar", "texto": "fase", "id": "fase-DEM-001-spike-1", "agente": "Esteira"})
        for ruim in ("fase-", "fase-a/b", "fase-" + "x" * 61):
            with self.assertRaises(relay.Recusa):
                relay.atender({"op": "enviar", "texto": "oi", "id": ruim, "agente": "Huggs"})

    def test_sem_automacao_e_url_fora_do_loopback(self):
        with mock.patch.object(relay, "AUTOMACAO", Path("/nao/existe")):
            with self.assertRaisesRegex(relay.Recusa, "Local scripts"):
                relay.atender({"op": "enviar", "texto": "oi", "id": "tg-42-1"})
        for url in ("http://exemplo.com:80", "http://127.0.0.1:1@outro.host/", "https://127.0.0.1:1"):
            (relay.AUTOMACAO / "url").write_text(url)
            with self.assertRaisesRegex(relay.Recusa, "loopback"):
                relay.atender({"op": "consultar", "entrega": "d1"})

    def test_erro_http_sem_token(self):
        (relay.AUTOMACAO / "token").write_text("outro-token")
        with self.assertRaises(relay.Recusa) as ctx:
            relay.atender({"op": "consultar", "entrega": "d1"})
        self.assertNotIn("outro-token", str(ctx.exception))

if __name__ == "__main__":
    unittest.main()
