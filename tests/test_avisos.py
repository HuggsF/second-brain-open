"""Aviso ao mantenedor pelo Telegram: chat da variável, token de arquivo, erro sem token nem chat."""
import json
import logging
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import httpx

from core import avisos

TOKEN = "123456:ficticio-ABCDEFGHIJKLMNOPQRSTUVWXYZabcd"
CHAT = "987654321"


class AvisosTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.arquivo = Path(tmp.name) / "token"
        self.arquivo.write_text(TOKEN + "\n", encoding="utf-8")
        self.env = {"TELEGRAM_TOKEN_ARQUIVO": str(self.arquivo), "HUGGSOS_TELEGRAM_CHAT": CHAT}
        self.pedidos = []

    def _cliente(self, status=200, corpo=None):
        def responder(pedido):
            self.pedidos.append(pedido)
            return httpx.Response(status, json={"ok": True} if corpo is None else corpo)
        return httpx.Client(transport=httpx.MockTransport(responder))

    def _enviar(self, env=None, status=200, corpo=None):
        with mock.patch.dict(os.environ, env or self.env, clear=True):
            avisos.enviar("olá", cliente=self._cliente(status, corpo))

    def test_envia_para_o_chat_da_variavel(self):
        self._enviar()
        (p,) = self.pedidos
        self.assertEqual(str(p.url), f"https://api.telegram.org/bot{TOKEN}/sendMessage")
        self.assertEqual(json.loads(p.content),
                         {"chat_id": CHAT, "text": "olá", "disable_web_page_preview": True})

    def test_botao_de_link_so_https(self):
        with mock.patch.dict(os.environ, self.env, clear=True):
            avisos.enviar("olá", cliente=self._cliente(), botao=("Abrir", "https://os.exemplo/confirmar/abc"))
            with self.assertRaises(avisos.AvisoFalhou):
                avisos.enviar("olá", cliente=self._cliente(), botao=("Abrir", "http://os.exemplo/x"))
        (p,) = self.pedidos
        self.assertEqual(json.loads(p.content)["reply_markup"],
                         {"inline_keyboard": [[{"text": "Abrir", "url": "https://os.exemplo/confirmar/abc"}]]})

    def test_resposta_a_uma_mensagem(self):
        with mock.patch.dict(os.environ, self.env, clear=True):
            avisos.enviar("olá", cliente=self._cliente(), responder_a=17)
        (p,) = self.pedidos
        self.assertEqual(json.loads(p.content)["reply_parameters"], {"message_id": 17, "allow_sending_without_reply": True})

    def test_variavel_ausente_chat_ou_token_estranho(self):
        sem_chat = {"TELEGRAM_TOKEN_ARQUIVO": str(self.arquivo)}
        for env in (sem_chat, {**self.env, "HUGGSOS_TELEGRAM_CHAT": "@outra_pessoa"},
                    {**self.env, "TELEGRAM_TOKEN_ARQUIVO": str(self.arquivo) + "-nao-existe"}):
            with self.assertRaises(avisos.AvisoFalhou):
                self._enviar(env)
        self.arquivo.write_text("../../outro/caminho", encoding="utf-8")
        with self.assertRaises(avisos.AvisoFalhou):
            self._enviar()
        self.assertEqual(self.pedidos, [])

    def test_recusa_do_telegram_vira_aviso_falhou_sem_expor_token_nem_chat(self):
        for status, corpo, classe in ((403, {"ok": False, "description": "bot was blocked"}, avisos.AvisoFalhou),
                                      (400, None, avisos.AvisoFalhou),
                                      # ambíguo: pode ter saído, então não se repete
                                      (500, None, avisos.AvisoIncerto), (502, None, avisos.AvisoIncerto),
                                      (200, {"ok": False}, avisos.AvisoIncerto)):
            with self.assertRaises(classe) as erro:
                self._enviar(status=status, corpo=corpo)
            self.assertNotIn(TOKEN, str(erro.exception))
            self.assertNotIn(CHAT, str(erro.exception))

    def test_conexao_recusada_falhou_e_resposta_perdida_incerto(self):
        for erro, classe in ((httpx.ConnectError("recusada"), avisos.AvisoFalhou),
                             (httpx.ReadTimeout("sem resposta"), avisos.AvisoIncerto)):
            def responder(pedido, erro=erro):
                raise erro
            with mock.patch.dict(os.environ, self.env, clear=True), self.assertRaises(classe) as pego:
                avisos.enviar("olá", cliente=httpx.Client(transport=httpx.MockTransport(responder)))
            self.assertNotIn(TOKEN, str(pego.exception))

    def test_log_do_httpx_nao_mostra_o_token(self):
        # o httpx registra a URL de cada pedido em INFO, e a URL do Telegram carrega o token
        self.assertGreaterEqual(logging.getLogger("httpx").getEffectiveLevel(), logging.WARNING)

    def test_texto_do_aviso_triagem(self):
        texto = avisos.texto_do_aviso("triagem", "DEM-001", "x" * 100, "", "https://os.exemplo/confirmar/abc")
        self.assertEqual(texto, "DEM-001 · " + "x" * 80
                         + ": triagem pronta, trilha sugerida a escolher. Abrir: https://os.exemplo/confirmar/abc")


if __name__ == "__main__":
    unittest.main()
