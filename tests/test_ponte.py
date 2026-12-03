"""Ponte Telegram → OpenBot: cada mensagem do mantenedor vai ao agente uma vez e a resposta volta sem pedir ok,
só quando faz sentido e não repete a mensagem anterior."""
import json
import socket
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from core import coletores, ponte
from core.briefing import EFEITO_TEXTO
from core.nucleo.outbox import Outbox

AGORA = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)


class PonteTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "demands.db"
        ponte.iniciar(self.db, AGORA - timedelta(minutes=5))
        self.perguntas = []

    def _msg(self, mid, texto, minutos=1):
        coletores.guardar(self.db, [("telegram", f"42:{mid}", (AGORA - timedelta(minutes=minutos)).isoformat(), texto)],
                          AGORA)

    def _agente(self, *respostas):
        fila = list(respostas)

        def perguntar(texto, id):
            self.perguntas.append((texto, id))
            r = fila.pop(0)
            if isinstance(r, Exception):
                raise r
            return r
        return perguntar

    def _enviados(self):
        return [i.dados["texto"] for i in Outbox(self.db).listar() if i.efeito == EFEITO_TEXTO]

    def test_mensagem_vai_ao_agente_e_resposta_volta_sem_pedir_ok(self):
        self._msg(1, "que horas roda o backup?")
        feitas = ponte.processar(self.db, self._agente("Às 3h."), AGORA)
        self.assertEqual(feitas, {"42:1": "enviada"})
        ((texto, id),) = self.perguntas
        self.assertIn("que horas roda o backup?", texto)
        self.assertEqual(id, "tg-42-1")  # chave de repetição do OpenBot: reenviar não cria outra mensagem
        self.assertEqual(self._enviados(), ["Às 3h."])
        self.assertFalse([i for i in Outbox(self.db).listar() if i.efeito == "aviso.telegram"])  # sem pedido de ok
        self.assertEqual(ponte.processar(self.db, self._agente(), AGORA), {})  # não pergunta de novo

    def test_resposta_igual_a_anterior_nao_sai(self):
        self._msg(1, "oi")
        self._msg(2, "e agora?")
        feitas = ponte.processar(self.db, self._agente("Tudo certo.", " tudo  certo. "), AGORA)
        self.assertEqual(feitas, {"42:1": "enviada", "42:2": "repetida"})
        self.assertEqual(self._enviados(), ["Tudo certo."])

    def test_eco_e_vazia_nao_saem(self):
        self._msg(1, "repete isso")
        self._msg(2, "e isso?")
        feitas = ponte.processar(self.db, self._agente("Repete isso", "   "), AGORA)
        self.assertEqual(feitas, {"42:1": "repetida", "42:2": "vazia"})
        self.assertEqual(self._enviados(), [])

    def test_falha_tenta_de_novo_e_desiste(self):
        self._msg(1, "oi")
        erro = ponte.PonteFalhou("OpenBot fora")
        self.assertEqual(ponte.processar(self.db, self._agente(erro), AGORA), {"42:1": "pendente"})
        self.assertEqual(ponte.processar(self.db, self._agente(erro, erro), AGORA), {"42:1": "pendente"})
        self.assertEqual(ponte.processar(self.db, self._agente(erro), AGORA), {"42:1": "falhou"})
        self.assertEqual(ponte.processar(self.db, self._agente(), AGORA), {})
        self.assertEqual(self._enviados(), [])

    def test_mensagem_de_antes_da_ponte_e_commit_ficam_fora(self):
        self._msg(1, "antiga", minutos=60)
        coletores.guardar(self.db, [("git:app", "a" * 40, AGORA.isoformat(), "feat: x")], AGORA)
        self.assertEqual(ponte.processar(self.db, self._agente(), AGORA), {})

    def test_resposta_longa_e_cortada(self):
        self._msg(1, "conta tudo")
        ponte.processar(self.db, self._agente("x" * 5000), AGORA)
        (texto,) = self._enviados()
        self.assertEqual(len(texto), ponte.MAX_RESPOSTA)

    def test_iniciar_nao_volta_o_inicio(self):
        ponte.iniciar(self.db, AGORA + timedelta(days=1))
        self._msg(1, "oi")
        self.assertEqual(ponte.processar(self.db, self._agente("olá"), AGORA), {"42:1": "enviada"})


class RelayClienteTests(unittest.TestCase):
    """O cliente do relay fala JSON por um socket Unix; erro do relay vira PonteFalhou sem detalhe de credencial."""

    def _servidor(self, resposta):
        tmp = tempfile.mkdtemp()
        caminho = str(Path(tmp) / "r.sock")
        if not hasattr(socket, "AF_UNIX"):
            self.skipTest("sem socket Unix nesta plataforma")
        srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        srv.bind(caminho)
        srv.listen(1)
        recebido = []

        def atender():
            con, _ = srv.accept()
            dados = b""
            while not dados.endswith(b"\n"):
                dados += con.recv(4096)
            recebido.append(json.loads(dados))
            con.sendall(json.dumps(resposta).encode() + b"\n")
            con.close()
            srv.close()
        threading.Thread(target=atender, daemon=True).start()
        return caminho, recebido

    def test_pergunta_e_resposta(self):
        caminho, recebido = self._servidor({"ok": True, "resposta": "Às 3h."})
        self.assertEqual(ponte.perguntar_ao_relay(caminho)("oi", "tg-42-1"), "Às 3h.")
        self.assertEqual(recebido, [{"texto": "oi", "id": "tg-42-1"}])

    def test_erro_do_relay(self):
        caminho, _ = self._servidor({"ok": False, "erro": "o agente espera uma pessoa no OpenBot"})
        with self.assertRaises(ponte.PonteFalhou):
            ponte.perguntar_ao_relay(caminho)("oi", "tg-42-1")

    def test_sem_relay(self):
        with self.assertRaises(ponte.PonteFalhou):
            ponte.perguntar_ao_relay("/nao/existe.sock")("oi", "tg-42-1")


if __name__ == "__main__":
    unittest.main()
