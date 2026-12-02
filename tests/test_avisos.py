"""Aviso ao mantenedor: destinatário da variável, Evolution só em loopback, erro sem chave nem número."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import httpx

from core import avisos

CHAVE = "chave-ficticia-123"
NUMERO = "5500000000000"


class AvisosTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        arquivo = Path(tmp.name) / "chave"
        arquivo.write_text(CHAVE + "\n", encoding="utf-8")
        self.env = {"EVOLUTION_URL": "http://127.0.0.1:8080", "EVOLUTION_INSTANCIA": "huggsos",
                    "EVOLUTION_CHAVE_ARQUIVO": str(arquivo), "HUGGSOS_WHATSAPP_MANTENEDOR": NUMERO}
        self.pedidos = []

    def _cliente(self, status=201):
        def responder(pedido):
            self.pedidos.append(pedido)
            return httpx.Response(status, json={})
        return httpx.Client(transport=httpx.MockTransport(responder))

    def _enviar(self, env=None, status=201):
        with mock.patch.dict(os.environ, env or self.env, clear=True):
            avisos.enviar("olá", cliente=self._cliente(status))

    def test_envia_para_o_numero_da_variavel(self):
        self._enviar()
        (p,) = self.pedidos
        self.assertEqual(str(p.url), "http://127.0.0.1:8080/message/sendText/huggsos")
        self.assertEqual(p.headers["apikey"], CHAVE)
        self.assertEqual(json.loads(p.content), {"number": NUMERO, "text": "olá"})

    def test_recusa_url_fora_do_loopback(self):
        for url in ("http://10.0.0.5:8080", "https://api.exemplo.com", "http://127.0.0.1.exemplo.com"):
            with self.assertRaises(avisos.AvisoFalhou):
                self._enviar({**self.env, "EVOLUTION_URL": url})
        self.assertEqual(self.pedidos, [])

    def test_variavel_ausente_e_instancia_estranha(self):
        for env in ({k: v for k, v in self.env.items() if k != "HUGGSOS_WHATSAPP_MANTENEDOR"},
                    {**self.env, "EVOLUTION_INSTANCIA": "../admin"}):
            with self.assertRaises(avisos.AvisoFalhou):
                self._enviar(env)
        self.assertEqual(self.pedidos, [])

    def test_erro_http_vira_aviso_falhou_sem_expor_chave(self):
        with self.assertRaises(avisos.AvisoFalhou) as erro:
            self._enviar(status=500)
        self.assertNotIn(CHAVE, str(erro.exception))
        self.assertNotIn(NUMERO, str(erro.exception))

    def test_conexao_recusada_falhou_e_resposta_perdida_incerto(self):
        for erro, classe in ((httpx.ConnectError("recusada"), avisos.AvisoFalhou),
                             (httpx.ReadTimeout("sem resposta"), avisos.AvisoIncerto)):
            def responder(pedido, erro=erro):
                raise erro
            with mock.patch.dict(os.environ, self.env, clear=True), self.assertRaises(classe):
                avisos.enviar("olá", cliente=httpx.Client(transport=httpx.MockTransport(responder)))

    def test_texto_do_aviso_triagem(self):
        texto = avisos.texto_do_aviso("triagem", "DEM-001", "x" * 100, "", "https://os.exemplo/confirmar/abc")
        self.assertEqual(texto, "DEM-001 · " + "x" * 80
                         + ": triagem pronta, trilha sugerida a escolher. Abrir: https://os.exemplo/confirmar/abc")


if __name__ == "__main__":
    unittest.main()
