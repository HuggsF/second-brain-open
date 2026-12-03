"""Ponte Telegram → OpenBot: cada mensagem do mantenedor vai ao agente uma vez e a resposta volta sem pedir ok,
só quando faz sentido e não repete a mensagem anterior."""
import json
import socket
import sqlite3
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from core import coletores, pausa, ponte
from core.briefing import EFEITO_TEXTO
from core.nucleo.outbox import Outbox

AGORA = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)


class RelayFalso:
    """enviar devolve uma entrega; consultar devolve o que o teste pôs em `entregas` (running por padrão)."""

    def __init__(self):
        self.enviados, self.entregas, self.falhar_envio, self.consultas = [], {}, 0, []

    def enviar(self, texto, id, agente=None):
        if self.falhar_envio:
            self.falhar_envio -= 1
            raise ponte.PonteFalhou("OpenBot fora")
        self.enviados.append((texto, id, agente))
        return f"d-{id}"

    def consultar(self, entrega, agente=None):
        self.consultas.append((entrega, agente))
        return self.entregas.get(entrega, {"status": "running", "resposta": None, "espera_pessoa": False})

    def responde(self, mid, texto):
        self.entregas[f"d-tg-42-{mid}"] = {"status": "completed", "resposta": texto}


class PonteTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "demands.db"
        ponte.iniciar(self.db, AGORA - timedelta(minutes=5))
        self.relay = RelayFalso()

    def _msg(self, mid, texto, minutos=1):
        coletores.guardar(self.db, [("telegram", f"42:{mid}", (AGORA - timedelta(minutes=minutos)).isoformat(), texto)],
                          AGORA)

    def _rodar(self, agora=AGORA):
        return ponte.processar(self.db, self.relay, agora)

    def _enviados(self):
        return [(i.dados["texto"], i.dados.get("responder_a")) for i in Outbox(self.db).listar() if i.efeito == EFEITO_TEXTO]

    def test_mensagem_vai_ao_agente_e_resposta_volta_sem_pedir_ok(self):
        self._msg(1, "que horas roda o backup?")
        self.assertEqual(self._rodar(), {"42:1": "aguardando"})
        ((texto, id, _),) = self.relay.enviados
        self.assertIn("que horas roda o backup?", texto)
        self.assertEqual(id, "tg-42-1")
        self.assertEqual(self._rodar(), {})  # o agente ainda trabalha: não manda de novo
        self.relay.responde(1, "Às 3h.")
        self.assertEqual(self._rodar(), {"42:1": "enviada"})
        self.assertEqual(self._enviados(), [("Às 3h.", 1)])  # em resposta à mensagem dele
        self.assertFalse([i for i in Outbox(self.db).listar() if i.efeito == "aviso.telegram"])  # sem pedido de ok
        self.assertEqual(self._rodar(), {})
        self.assertEqual(len(self.relay.enviados), 1)

    def test_pausar_nao_vai_ao_agente(self):
        self._msg(1, "/pausar@HuggsBot")
        self.assertEqual(self._rodar(), {"42:1": "comando"})
        self.assertEqual(self.relay.enviados, [])
        self.assertTrue(pausa.pausado(self.db))
        self.assertEqual(self._enviados(), [("Pausado. Nada novo roda até /retomar.", 1)])
        self.assertEqual(self._rodar(), {})  # comando tratado não volta

    def test_comando_com_caixa_e_espacos(self):
        self._msg(1, "  /Retomar ")
        self._rodar()
        self.assertEqual(self._enviados(), [("Não estava pausado.", 1)])

    def test_pausar_duas_vezes_e_retomar(self):
        self._msg(1, "/pausar", minutos=3)
        self._msg(2, "/pausar", minutos=2)
        self._msg(3, "/retomar", minutos=1)
        self._rodar()
        self.assertEqual([t for t, _ in self._enviados()],
                         ["Pausado. Nada novo roda até /retomar.", "Já estava pausado.", "Retomado."])
        self.assertFalse(pausa.pausado(self.db))

    def test_estado(self):
        self._msg(1, "/estado", minutos=2)
        self._rodar()
        pausa.pausar(self.db, "telegram", AGORA)
        self._msg(2, "/estado", minutos=1)
        self._rodar()
        self.assertEqual([t for t, _ in self._enviados()],
                         ["Rodando.", f"Pausado desde {AGORA.isoformat(timespec='seconds')} por telegram."])

    def test_estado_diz_quem_esta_sem_sinal_e_as_travas(self):
        from core import pulsos
        pulsos.bater(self.db, "despachante", AGORA - timedelta(minutes=10))
        pulsos.bater(self.db, "coletor", AGORA - timedelta(minutes=10))  # dentro dos 75 min
        self._msg(1, "/estado", minutos=2)
        self._rodar()
        pulsos.registrar_trava(self.db, "nucleo", AGORA, lenta=False)
        pausa.pausar(self.db, "telegram", AGORA)
        self._msg(2, "/estado", minutos=1)
        self._rodar()
        self.assertEqual([t for t, _ in self._enviados()], [
            "Rodando.\nSem sinal: despachante (08:50).",
            f"Pausado desde {AGORA.isoformat(timespec='seconds')} por telegram.\nSem sinal: despachante (08:50)."
            "\nTravas do banco hoje: 1 bloqueios, 0 esperas lentas."])

    def test_espera_lenta_pela_trava_conta_para_a_ponte(self):
        from unittest import mock
        from core import pulsos
        self._msg(1, "/estado", minutos=2)
        self._msg(2, "oi", minutos=1)
        self.relay.responde(2, "olá")
        with mock.patch("core.pulsos.time.monotonic", side_effect=[0.0, 1.5, 0.0, 3.0]):
            self._rodar()  # o comando e a decisão da resposta, cada um com sua transação
        c = sqlite3.connect(self.db)
        self.assertEqual(c.execute("SELECT servico, bloqueios, lentas FROM travas").fetchall(), [("ponte", 0, 2)])
        c.close()

    def test_comando_nao_vira_resposta_anterior(self):
        self._msg(1, "/retomar", minutos=2)
        self._msg(2, "volta?", minutos=1)
        self.relay.responde(2, "Não estava pausado.")
        self._rodar()
        self._rodar()
        self.assertEqual([t for t, _ in self._enviados()], ["Não estava pausado.", "Não estava pausado."])

    def test_texto_depois_do_nome_do_bot_vai_ao_agente(self):
        self._msg(1, "/pausar@HuggsBot o backup?")
        self.assertEqual(self._rodar(), {"42:1": "aguardando"})
        self.assertFalse(pausa.pausado(self.db))

    def test_texto_que_so_comeca_com_comando_vai_ao_agente(self):
        self._msg(1, "/pausar o backup amanhã?")
        self.assertEqual(self._rodar(), {"42:1": "aguardando"})

    def test_espera_curta_so_com_resposta_do_agente_pendente(self):
        self.assertEqual(ponte.espera_do_telegram(self.db), ponte.ESPERA_LONGA_S)
        self._msg(1, "oi")
        self._rodar()  # foi ao agente; a resposta ainda não veio
        self.assertEqual(ponte.espera_do_telegram(self.db), ponte.ESPERA_CURTA_S)
        self.relay.responde(1, "Oi!")
        self._rodar()
        self.assertEqual(ponte.espera_do_telegram(self.db), ponte.ESPERA_LONGA_S)
        self.assertLessEqual(ponte.ESPERA_CURTA_S, 2)

    def test_resposta_igual_a_anterior_nao_sai(self):
        self._msg(1, "oi")
        self._msg(2, "e agora?")
        self.relay.responde(1, "Tudo certo.")
        self.relay.responde(2, " tudo  certo. ")
        self.assertEqual(self._rodar(), {"42:1": "enviada", "42:2": "repetida"})
        self.assertEqual(self._enviados(), [("Tudo certo.", 1)])

    def test_anterior_e_a_ultima_posta_na_fila_nao_a_mais_recente_pelo_relogio(self):
        self._msg(1, "um")
        self._msg(2, "dois")
        self._msg(3, "tres")
        self.relay.responde(1, "A")
        self._rodar(AGORA + timedelta(hours=1))
        self.relay.responde(2, "B")
        self._rodar(AGORA)  # relógio voltou
        self.relay.responde(3, "A")
        self.assertEqual(self._rodar(AGORA), {"42:3": "enviada"})  # a anterior é B, não A

    def test_eco_do_pedido_e_vazia_nao_saem(self):
        self._msg(1, "repete isso")
        self._msg(2, "e isso?")
        self._msg(3, "e aquilo?")
        self.relay.responde(1, "Repete isso")
        self.relay.responde(2, "   ")
        self.relay.responde(3, "Mensagem do Hugo pelo Telegram. Responda em português...")
        self.assertEqual(self._rodar(), {"42:1": "repetida", "42:2": "vazia", "42:3": "repetida"})
        self.assertEqual(self._enviados(), [])

    def test_agente_esperando_pessoa_nao_perde_a_resposta(self):
        self._msg(1, "oi")
        self.relay.entregas["d-tg-42-1"] = {"status": "running", "resposta": None, "espera_pessoa": True}
        for h in (1, 2, 5):
            self.assertNotIn("falhou", self._rodar(AGORA + timedelta(hours=h)).values())
        self.relay.responde(1, "olá")
        self.assertEqual(self._rodar(AGORA + timedelta(hours=6)), {"42:1": "enviada"})
        self.assertEqual(len(self.relay.enviados), 1)  # nunca reenviou a mensagem ao agente

    def test_prazo_vencido_avisa(self):
        self._msg(1, "oi")
        self.relay.entregas["d-tg-42-1"] = {"status": "running", "resposta": None, "espera_pessoa": True}
        self._rodar()
        self.assertEqual(self._rodar(AGORA + timedelta(hours=25)), {"42:1": "expirada"})
        ((texto, mid),) = self._enviados()
        self.assertIn("espera alguém no OpenBot", texto)
        self.assertEqual(self._rodar(AGORA + timedelta(hours=26)), {})

    def test_falha_no_envio_tenta_de_novo_e_avisa(self):
        self._msg(1, "oi")
        self.relay.falhar_envio = 3
        self.assertEqual(self._rodar(), {"42:1": "pendente"})
        self.assertEqual(self._rodar(), {"42:1": "pendente"})
        self.assertEqual(self._rodar(), {"42:1": "falhou"})
        self.assertEqual(self._rodar(), {})
        ((texto, _),) = self._enviados()
        self.assertIn("Não consegui a resposta do OpenBot", texto)

    def test_vez_do_agente_que_falha_avisa(self):
        self._msg(1, "oi")
        self.relay.entregas["d-tg-42-1"] = {"status": "failed"}
        self.assertEqual(self._rodar(), {"42:1": "falhou"})
        self.assertIn("failed", self._enviados()[0][0])

    def test_mensagem_de_antes_da_ponte_e_commit_ficam_fora(self):
        self._msg(1, "antiga", minutos=60)
        coletores.guardar(self.db, [("git:app", "a" * 40, AGORA.isoformat(), "feat: x")], AGORA)
        self.assertEqual(self._rodar(), {})

    def test_resposta_longa_e_cortada(self):
        self._msg(1, "conta tudo")
        self.relay.responde(1, "x" * 5000)
        self._rodar()
        ((texto, _),) = self._enviados()
        self.assertEqual(len(texto), ponte.MAX_RESPOSTA)

    def test_iniciar_nao_volta_o_inicio(self):
        ponte.iniciar(self.db, AGORA + timedelta(days=1))
        self._msg(1, "oi")
        self.assertEqual(self._rodar(), {"42:1": "aguardando"})

    def test_estado_traz_a_taxa_do_portao_por_dono(self):
        from core import evidencias
        from core.portoes import Parecer
        for passa in (True, True, True, True, False):
            evidencias.gravar(self.db, "DEM-001", "spike", "Esteira", Parecer(passa, []), {}, AGORA - timedelta(days=1))
        evidencias.gravar(self.db, "DEM-002", "spike", "Outro", Parecer(True, []), {}, AGORA - timedelta(days=40))
        evidencias.gravar(self.db, "DEM-002", "spec", "Outro", Parecer(False, []), {}, AGORA)
        self._msg(1, "/estado")
        self._rodar()
        self.assertEqual([t for t, _ in self._enviados()],
                         ["Rodando.\nPortão (30 dias): Esteira 4/5 (pronto para o próximo dono), Outro 0/1."])

    def _rotas(self, texto):
        arquivo = Path(self.db).parent / "rotas.txt"
        arquivo.write_text(texto, encoding="utf-8")
        patcher = mock.patch.dict("os.environ", {"HUGGSOS_ROTAS": str(arquivo)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_rotas_le_o_mapa(self):
        arquivo = Path(self.db).parent / "r.txt"
        arquivo.write_text("# mapa\n\nesteira = Esteira de entrega\n@Dev=Dev\nsem-igual\n", encoding="utf-8")
        self.assertEqual(ponte.rotas(str(arquivo)), {"esteira": "Esteira de entrega", "dev": "Dev"})
        self.assertEqual(ponte.rotas(None), {})
        self.assertEqual(ponte.rotas(str(arquivo) + ".falta"), {})

    def test_prefixo_conhecido_vai_ao_agente_e_a_consulta_tambem(self):
        self._rotas("esteira=Esteira\n")
        self._msg(1, "@Esteira  como está a DEM-001?")
        self.assertEqual(self._rodar(), {"42:1": "aguardando"})
        ((texto, id, agente),) = self.relay.enviados
        self.assertTrue(texto.endswith("\n\ncomo está a DEM-001?"))
        self.assertEqual((id, agente), ("tg-42-1", "Esteira"))
        self.relay.responde(1, "Em spike.")
        self.assertEqual(self._rodar(), {"42:1": "enviada"})
        self.assertEqual(self.relay.consultas[-1], ("d-tg-42-1", "Esteira"))
        self.assertEqual(sqlite3.connect(self.db).execute("SELECT agente FROM ponte").fetchone(), ("Esteira",))

    def test_prefixo_desconhecido_responde_a_lista_sem_chamar_o_relay(self):
        self._rotas("esteira=Esteira\ndev=Dev\n")
        self._msg(1, "@x faz isso")
        self.assertEqual(self._rodar(), {"42:1": "comando"})
        self.assertEqual(self.relay.enviados, [])
        self.assertEqual(self._enviados(), [("Não conheço @x. Agentes: @dev, @esteira.", 1)])
        self.assertEqual(self._rodar(), {})

    def test_prefixo_sem_mapa(self):
        self._msg(1, "@x oi")
        self._rodar()
        self.assertEqual(self._enviados(), [("Não conheço @x. Nenhum agente além do padrão.", 1)])
        self.assertEqual(self.relay.enviados, [])

    def test_sem_prefixo_vai_ao_padrao(self):
        self._rotas("esteira=Esteira\n")
        self._msg(1, "oi")
        self._rodar()
        self.assertEqual(self.relay.enviados[0][2], None)

    def test_repeticao_vale_por_agente(self):
        self._rotas("esteira=Esteira\n")
        self._msg(1, "oi", minutos=3)
        self._msg(2, "@esteira oi", minutos=2)
        self._msg(3, "@esteira de novo", minutos=1)
        for mid in (1, 2, 3):
            self.relay.responde(mid, "Tudo certo.")
        estados = self._rodar()
        self.assertEqual(estados, {"42:1": "enviada", "42:2": "enviada", "42:3": "repetida"})
        self.assertEqual(self._enviados(), [("Tudo certo.", 1), ("Tudo certo.", 2)])

    def test_coluna_agente_entra_em_banco_antigo(self):
        c = sqlite3.connect(self.db)
        c.execute("DROP TABLE ponte")  # a de iniciar já tem a coluna
        c.execute("CREATE TABLE ponte (id_externo TEXT PRIMARY KEY, estado TEXT NOT NULL, tentativas INTEGER NOT NULL"
                  " DEFAULT 0, entrega TEXT, resposta TEXT, seq INTEGER, criada TEXT NOT NULL, atualizada TEXT NOT NULL)")
        c.commit()
        c.close()
        self._msg(1, "oi")
        self.assertEqual(self._rodar(), {"42:1": "aguardando"})
        self.assertEqual(ponte.espera_do_telegram(self.db), ponte.ESPERA_CURTA_S)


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
        caminho, recebido = self._servidor({"ok": True, "entrega": "d1"})
        self.assertEqual(ponte.RelaySocket(caminho).enviar("oi", "tg-42-1"), "d1")
        self.assertEqual(recebido, [{"op": "enviar", "texto": "oi", "id": "tg-42-1"}])

    def test_erro_do_relay(self):
        caminho, _ = self._servidor({"ok": False, "erro": "o agente espera uma pessoa no OpenBot"})
        with self.assertRaises(ponte.PonteFalhou):
            ponte.RelaySocket(caminho).enviar("oi", "tg-42-1")

    def test_agente_so_vai_quando_vem(self):
        pedidos = []
        cliente = ponte.RelaySocket("/x.sock")
        with mock.patch.object(cliente, "_pedir", side_effect=lambda c: pedidos.append(c) or {"ok": True, "entrega": "d1"}):
            cliente.enviar("oi", "tg-42-1")
            cliente.enviar("fase", "fase-DEM-001-spike-1", agente="Esteira")
            cliente.consultar("d1")
            cliente.consultar("d1", agente="Esteira")
        self.assertEqual(pedidos, [{"op": "enviar", "texto": "oi", "id": "tg-42-1"},
                                   {"op": "enviar", "texto": "fase", "id": "fase-DEM-001-spike-1", "agente": "Esteira"},
                                   {"op": "consultar", "entrega": "d1"},
                                   {"op": "consultar", "entrega": "d1", "agente": "Esteira"}])

    def test_sem_relay(self):
        with self.assertRaises(ponte.PonteFalhou):
            ponte.RelaySocket("/nao/existe.sock").consultar("d1")


if __name__ == "__main__":
    unittest.main()
