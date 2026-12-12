"""Conector Google: link de uso único, troca do código, autorização 0600 e erro sem segredo."""
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx

from core import google_conector as g

SEGREDO = "segredo-do-cliente-ficticio"


class ConectorTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.rt = Path(tmp.name)
        (self.rt / g.CLIENTE).write_text(json.dumps({"web": {"client_id": "cid", "client_secret": SEGREDO}}))
        self.pedidos = []

    def _cliente(self, status=200, corpo=None):
        def responder(pedido):
            self.pedidos.append(dict(parse_qs(pedido.content.decode())))
            return httpx.Response(status, json=corpo if corpo is not None else {"refresh_token": "r1", "access_token": "a1"})
        return httpx.Client(transport=httpx.MockTransport(responder))

    def _estado(self, url):
        q = parse_qs(urlparse(url).query)
        self.assertEqual(q["redirect_uri"], ["https://os.exemplo.test/api/google/retorno"])
        self.assertEqual(q["scope"], [g.ESCOPO])
        return q["state"][0]

    def test_link_e_conclusao(self):
        estado = self._estado(g.link(self.rt, "https://os.exemplo.test"))
        g.concluir(self.rt, "codigo", estado, self._cliente())
        self.assertEqual(json.loads((self.rt / g.AUTORIZACAO).read_text())["refresh_token"], "r1")
        if os.name != "nt":
            self.assertEqual((self.rt / g.AUTORIZACAO).stat().st_mode & 0o777, 0o600)
        self.assertTrue((self.rt / g.CONECTOU).exists())
        self.assertFalse((self.rt / g.PEDIDO).exists())
        self.assertEqual(g.acesso(self.rt, self._cliente()), "a1")
        self.assertEqual(self.pedidos[-1]["grant_type"], ["refresh_token"])

    def test_uso_unico_estado_errado_e_vencido(self):
        estado = self._estado(g.link(self.rt, "https://os.exemplo.test"))
        with self.assertRaises(g.ConectorFalhou):
            g.concluir(self.rt, "codigo", "outro", self._cliente())
        with self.assertRaises(g.ConectorFalhou):  # o pedido foi consumido pela tentativa errada
            g.concluir(self.rt, "codigo", estado, self._cliente())
        estado = self._estado(g.link(self.rt, "https://os.exemplo.test"))
        pedido = json.loads((self.rt / g.PEDIDO).read_text())
        pedido["criado"] = int(time.time()) - g.VALIDADE_DO_LINK - 1
        (self.rt / g.PEDIDO).write_text(json.dumps(pedido))
        with self.assertRaises(g.ConectorFalhou):
            g.concluir(self.rt, "codigo", estado, self._cliente())
        self.assertFalse((self.rt / g.AUTORIZACAO).exists())

    def test_recusa_sem_segredo_na_mensagem(self):
        estado = self._estado(g.link(self.rt, "https://os.exemplo.test"))
        with self.assertRaises(g.ConectorFalhou) as erro:
            g.concluir(self.rt, "codigo", estado, self._cliente(400, {"error": "invalid_grant"}))
        self.assertIn("invalid_grant", str(erro.exception))
        self.assertNotIn(SEGREDO, str(erro.exception))

    def test_link_so_https(self):
        with self.assertRaises(g.ConectorFalhou):
            g.link(self.rt, "http://os.exemplo.test")


if __name__ == "__main__":
    unittest.main()
