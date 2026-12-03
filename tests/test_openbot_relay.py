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
            e["consultas"] = e.get("consultas", 0) + 1
            fim = e["consultas"] >= 2
            return self._json(200, {"id": "d1", "status": e.get("final", "completed") if fim else "running",
                                    "answer": "Às 3h." if fim else None})
        self._json(404, {})

    def do_POST(self):
        corpo = json.loads(self.rfile.read(int(self.headers["content-length"])))
        self.estado.setdefault("mensagens", []).append((self.path, corpo))
        self._json(200, {"messageId": "m1", "deliveries": [{"id": "d1", "recipientAgentId": "a1", "status": "queued"}]})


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

    def _responder(self, pedido):
        return relay.responder(pedido, dormir=lambda s: None)

    def test_manda_espera_e_devolve_a_resposta(self):
        self.assertEqual(self._responder({"texto": "que horas?", "id": "tg-42-7"}), "Às 3h.")
        ((caminho, corpo),) = Falso.estado["mensagens"]
        self.assertEqual(caminho, "/v1/agents/a1/messages")
        self.assertEqual(corpo, {"text": "que horas?", "clientMessageId": "tg-42-7"})

    def test_agente_que_espera_pessoa_e_falha_viram_recusa_sem_token(self):
        Falso.estado["pendente"] = {"prompts": [], "approvals": [{"id": "x"}], "browserTakeovers": []}
        with self.assertRaisesRegex(relay.Recusa, "espera uma pessoa"):
            self._responder({"texto": "oi", "id": "tg-42-1"})
        Falso.estado = {"agentes": [{"id": "a1", "name": "Huggs"}], "final": "failed"}
        with self.assertRaises(relay.Recusa) as ctx:
            self._responder({"texto": "oi", "id": "tg-42-2"})
        self.assertNotIn(TOKEN, str(ctx.exception))

    def test_pedido_ruim_e_varios_agentes(self):
        for ruim in ({"texto": "", "id": "tg-1"}, {"texto": "oi", "id": "../x"}, ["oi"], {"texto": "x" * 9000, "id": "tg-1"}):
            with self.assertRaises(relay.Recusa):
                self._responder(ruim)
        Falso.estado["agentes"].append({"id": "a2", "name": "Outro"})
        with self.assertRaisesRegex(relay.Recusa, "2 agentes"):
            self._responder({"texto": "oi", "id": "tg-42-3"})
        with mock.patch.object(relay, "AGENTE", "huggs"):
            self.assertEqual(self._responder({"texto": "oi", "id": "tg-42-3"}), "Às 3h.")

    def test_sem_automacao_e_url_fora_do_loopback(self):
        with mock.patch.object(relay, "AUTOMACAO", Path("/nao/existe")):
            with self.assertRaisesRegex(relay.Recusa, "Local scripts"):
                self._responder({"texto": "oi", "id": "tg-42-1"})
        (relay.AUTOMACAO / "url").write_text("http://exemplo.com:80")
        with self.assertRaisesRegex(relay.Recusa, "loopback"):
            self._responder({"texto": "oi", "id": "tg-42-1"})


if __name__ == "__main__":
    unittest.main()
