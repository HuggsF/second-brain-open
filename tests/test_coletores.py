"""Coletores (Telegram e commits) e detector de recorrência com a taxa de utilidade das sugestões."""
import json
import os
import subprocess
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import httpx

from core import coletores, inbox, recorrencia
from core.avisos import AvisoFalhou

AGORA = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)
TOKEN = "123456:" + "A" * 35


def _ts(dias_atras: float) -> int:
    return int((AGORA - timedelta(days=dias_atras)).timestamp())


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.db = self.base / "demands.db"
        self.vault = self.base / "vault"
        self.vault.mkdir()
        arq = self.base / "token"
        arq.write_text(TOKEN, encoding="utf-8")
        env = mock.patch.dict(os.environ, {"HUGGSOS_TELEGRAM_CHAT": "42", "TELEGRAM_TOKEN_ARQUIVO": str(arq)})
        env.start()
        self.addCleanup(env.stop)


class TelegramTests(Base):
    def _cliente(self, atualizacoes, pedidos):
        def tratar(req):
            pedidos.append(dict(req.url.params))
            return httpx.Response(200, json={"ok": True, "result": atualizacoes})
        return httpx.Client(transport=httpx.MockTransport(tratar))

    def test_so_texto_do_chat_do_mantenedor_e_offset_anda(self):
        ats = [
            {"update_id": 10, "message": {"message_id": 7, "chat": {"id": 42}, "from": {"id": 42}, "date": _ts(1),
                                          "text": "lembrar do backup do vault"}},
            {"update_id": 11, "message": {"chat": {"id": 99}, "date": _ts(1), "text": "estranho"}},
            {"update_id": 12, "message": {"chat": {"id": 42}, "from": {"id": 42}, "date": _ts(1), "text": "/start"}},
            {"update_id": 13, "message": {"chat": {"id": 42}, "date": _ts(1), "photo": []}},
        ]
        pedidos = []
        self.assertEqual(coletores.coletar_telegram(self.db, AGORA, self._cliente(ats, pedidos)), 1)
        self.assertEqual(pedidos[0]["offset"], "0")
        (linha,) = coletores.recentes(self.db, AGORA - timedelta(days=2))
        self.assertEqual(linha[0], "telegram")
        self.assertEqual(linha[2], "lembrar do backup do vault")
        self.assertEqual(coletores.coletar_telegram(self.db, AGORA, self._cliente(ats[:1], pedidos)), 0)  # repetida
        self.assertEqual(pedidos[1]["offset"], "14")

    def test_comandos_da_pausa_entram_e_outros_comandos_nao(self):
        ats = [{"update_id": 20 + i, "message": {"message_id": 50 + i, "chat": {"id": 42}, "from": {"id": 42},
                                                "date": _ts(1), "text": t}}
               for i, t in enumerate(["/pausar", "/Retomar@HuggsBot", "/estado", "/start", "/pausar o backup"])]
        self.assertEqual(coletores.coletar_telegram(self.db, AGORA, self._cliente(ats, [])), 3)
        self.assertEqual([t for _, _, t in coletores.recentes(self.db, AGORA - timedelta(days=2))],
                         ["/pausar", "/Retomar@HuggsBot", "/estado"])

    def test_ponte_recebe_o_comando_pelo_coletor(self):
        from core import pausa, ponte
        ponte.iniciar(self.db, AGORA - timedelta(days=2))
        ats = [{"update_id": 30, "message": {"message_id": 60, "chat": {"id": 42}, "from": {"id": 42},
                                             "date": _ts(1), "text": "/pausar"}}]
        coletores.coletar_telegram(self.db, AGORA, self._cliente(ats, []))
        self.assertEqual(ponte.processar(self.db, None, AGORA), {"42:60": "comando"})  # sem relay: não vai ao agente
        self.assertTrue(pausa.pausado(self.db))

    def test_falha_nao_anda_o_offset_nem_mostra_o_token(self):
        cliente = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(502)))
        with self.assertRaises(AvisoFalhou) as ctx:
            coletores.coletar_telegram(self.db, AGORA, cliente)
        self.assertNotIn(TOKEN, str(ctx.exception))
        pedidos = []
        coletores.coletar_telegram(self.db, AGORA, self._cliente([], pedidos))
        self.assertEqual(pedidos[0]["offset"], "0")

    def test_depois_de_uma_semana_sem_updates_volta_ao_offset_zero(self):
        # o Bot API sorteia o próximo update_id depois de uma semana: um offset velho e alto apagaria as mensagens
        msg = lambda uid, mid, dias: {"update_id": uid, "message": {"message_id": mid, "chat": {"id": 42},
                                      "from": {"id": 42}, "date": _ts(dias), "text": f"nota {mid}"}}
        pedidos = []
        coletores.coletar_telegram(self.db, AGORA - timedelta(days=8), self._cliente([msg(900, 1, 8)], pedidos))
        coletores.coletar_telegram(self.db, AGORA - timedelta(days=2), self._cliente([], pedidos))
        self.assertEqual(pedidos[1]["offset"], "901")  # dentro da semana: segue
        self.assertEqual(coletores.coletar_telegram(self.db, AGORA, self._cliente([msg(5, 2, 0)], pedidos)), 1)
        self.assertEqual(pedidos[2]["offset"], "0")
        coletores.coletar_telegram(self.db, AGORA, self._cliente([], pedidos))
        self.assertEqual(pedidos[3]["offset"], "6")

    def test_encaminhada_ou_de_outra_pessoa_fica_fora(self):
        base = {"chat": {"id": 42}, "date": _ts(1), "text": "texto de alguém"}
        ats = [{"update_id": 1, "message": {**base, "message_id": 1, "from": {"id": 7}}},
               {"update_id": 2, "message": {**base, "message_id": 2, "from": {"id": 42},
                                            "forward_origin": {"type": "user"}}},
               {"update_id": 3, "message": {**base, "message_id": 3, "from": {"id": 42}, "forward_date": 1}}]
        self.assertEqual(coletores.coletar_telegram(self.db, AGORA, self._cliente(ats, [])), 0)

    def test_resposta_com_formato_estranho_vira_falha_limpa(self):
        for corpo in ([1, 2], {"ok": True, "result": "x"}, {"ok": True, "result": [1]}):
            cliente = httpx.Client(transport=httpx.MockTransport(lambda r, c=corpo: httpx.Response(200, json=c)))
            if corpo == {"ok": True, "result": [1]}:
                self.assertEqual(coletores.coletar_telegram(self.db, AGORA, cliente), 0)
                continue
            with self.assertRaises(AvisoFalhou):
                coletores.coletar_telegram(self.db, AGORA, cliente)

    def test_retencao_de_30_dias(self):
        coletores.guardar(self.db, [("telegram", "1", (AGORA - timedelta(days=31)).isoformat(), "velha"),
                                    ("telegram", "2", (AGORA - timedelta(days=1)).isoformat(), "nova")], AGORA)
        self.assertEqual([t for _, _, t in coletores.recentes(self.db, AGORA - timedelta(days=60))], ["nova"])


class CommitsTests(Base):
    def test_assuntos_dos_commits_sem_merge_e_sem_duplicar(self):
        repo = self.base / "repo"
        repo.mkdir()
        git = ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t"]
        subprocess.run(git[:3] + ["init", "-q"], check=True)
        subprocess.run(git + ["commit", "-q", "--allow-empty", "-m", "feat(coletor): coleta do telegram"], check=True)
        self.assertEqual(coletores.coletar_commits(self.db, [repo, self.base / "nao-e-repo"], datetime.now(timezone.utc)), 1)
        self.assertEqual(coletores.coletar_commits(self.db, [repo], datetime.now(timezone.utc)), 0)
        ((fonte, _, texto),) = coletores.recentes(self.db, datetime.now(timezone.utc) - timedelta(days=1))
        self.assertEqual((fonte, texto), ("git:repo", "feat(coletor): coleta do telegram"))


class RecorrenciaTests(Base):
    def _coletas(self, termo_dias):
        itens = []
        for n, (texto, dias_atras) in enumerate(termo_dias):
            itens.append(("telegram", str(n), (AGORA - timedelta(days=dias_atras)).isoformat(), texto))
        coletores.guardar(self.db, itens, AGORA)

    def test_termos_ignora_prefixo_de_commit_e_palavras_comuns(self):
        self.assertEqual(recorrencia.termos("fix(briefing): corrige a concordância para todos"),
                         {"concordancia"})

    def test_termos_ignora_o_vocabulario_do_proprio_sistema(self):
        # nomes de pasta e do próprio sistema se repetem nos commits sem ser assunto novo
        self.assertEqual(recorrencia.termos("feat(fichas): agente e demanda no diario do vault e nas notas"),
                         set())
        self.assertEqual(recorrencia.termos("docs: ficha do backup"), {"backup"})

    def test_termos_sem_links_nem_conversa(self):
        self.assertEqual(recorrencia.termos("olha isso https://github.com/x/y quero ver amanha www.site.com.br"), set())

    def test_proposta_pendente_nao_e_repetida(self):
        self._coletas([("backup", d) for d in (1, 2, 3)])
        self.assertEqual(len(recorrencia.detectar(self.db, self.vault, AGORA)), 1)
        depois = AGORA + timedelta(days=31)
        coletores.guardar(self.db, [("telegram", f"n{d}", (depois - timedelta(days=d)).isoformat(), "backup")
                                    for d in (1, 2, 3)], depois)
        self.assertEqual(recorrencia.detectar(self.db, self.vault, depois), [])  # a primeira segue sem resposta

    def test_tres_dias_viram_sugestao_dois_nao_e_nao_repete(self):
        self._coletas([("backup do vault falhou", 1), ("ver backup amanhã", 2), ("backup ok?", 3),
                       ("reunião com fornecedor", 1), ("fornecedor ligou", 2),
                       ("backup de novo", 1.1)])  # mesmo dia não conta duas vezes
        (arq,) = recorrencia.detectar(self.db, self.vault, AGORA)
        texto = arq.read_text(encoding="utf-8")
        self.assertIn("Assunto recorrente: backup", texto)
        self.assertIn("3 dias diferentes", texto)
        self.assertIn("origem: coletor", texto)
        self.assertEqual(recorrencia.detectar(self.db, self.vault, AGORA + timedelta(hours=1)), [])
        self.assertEqual(len(recorrencia.detectar(self.db, self.vault, AGORA + timedelta(days=31))), 0)  # saiu da janela

    def test_comandos_nao_viram_assunto_recorrente(self):
        self._coletas([("/pausar", 1), ("/pausar", 2), ("/pausar", 3)])
        self.assertEqual(recorrencia.detectar(self.db, self.vault, AGORA), [])

    def test_no_maximo_tres_por_rodada(self):
        self._coletas([(f"alpha bravo charlie delta foxtrot {d}", d) for d in (1, 2, 3)])
        self.assertEqual(len(recorrencia.detectar(self.db, self.vault, AGORA)), 3)
        self.assertEqual(len(recorrencia.detectar(self.db, self.vault, AGORA)), 2)

    def test_utilidade_le_aprovadas_e_recusadas_do_vault(self):
        self._coletas([(f"alpha bravo charlie {d}", d) for d in (1, 2, 3)])
        a, b, c = recorrencia.detectar(self.db, self.vault, AGORA)
        self.assertEqual(recorrencia.utilidade(self.vault, AGORA), (0, 0, 3))
        inbox.aprovar(self.vault, a.relative_to(self.vault).as_posix(), "notas")
        inbox.recusar(self.vault, b.relative_to(self.vault).as_posix())
        self.assertEqual(recorrencia.utilidade(self.vault, AGORA), (1, 2, 1))
        inbox.propor(self.vault, "outra", "Assunto recorrente: x", "corpo", agora=AGORA)  # outra origem não conta
        self.assertEqual(recorrencia.utilidade(self.vault, AGORA), (1, 2, 1))
        self.assertEqual(recorrencia.utilidade(self.vault, AGORA + timedelta(days=31)), (0, 0, 0))
        nota = next((self.vault / "notas").glob("*.md"))
        nota.write_text(nota.read_text(encoding="utf-8").replace("status: ativo", "status: arquivada"), encoding="utf-8")
        lixeira = self.vault / ".trash"
        lixeira.mkdir()
        (lixeira / "x.md").write_text(nota.read_text(encoding="utf-8"), encoding="utf-8")
        self.assertEqual(recorrencia.utilidade(self.vault, AGORA), (1, 2, 1))  # status mudado conta; lixeira não



class CliTests(Base):
    def _rodar(self, *args, env=None):
        from click.testing import CliRunner
        from cli import cli
        from config import settings
        with mock.patch.object(settings, "demands_db", self.db), mock.patch.object(settings, "vault_dir", self.vault):
            return CliRunner().invoke(cli, ["coletor", *args], env=env)

    def test_utilidade_portao_de_50(self):
        self.assertEqual(self._rodar("utilidade").exit_code, 2)
        coletores.guardar(self.db, [("telegram", str(d), (datetime.now(timezone.utc) - timedelta(days=d)).isoformat(),
                                     f"alpha bravo {d}") for d in (1, 2, 3)], datetime.now(timezone.utc))
        a, b = recorrencia.detectar(self.db, self.vault, datetime.now(timezone.utc))
        inbox.recusar(self.vault, a.relative_to(self.vault).as_posix())
        r = self._rodar("utilidade")
        self.assertEqual(r.exit_code, 1, r.output)
        inbox.aprovar(self.vault, b.relative_to(self.vault).as_posix(), "notas")
        r = self._rodar("utilidade")
        self.assertEqual(r.exit_code, 0, r.output)
        self.assertIn("1 de 2 sugestões úteis (50%)", r.output)

    def test_rodar_com_a_ponte_nao_le_o_telegram(self):
        r = self._rodar("rodar", "--sem-telegram", env={"HUGGSOS_TELEGRAM_CHAT": "", "HUGGSOS_REPOS": ""})
        self.assertEqual(r.exit_code, 0, r.output)
        self.assertNotIn("telegram", r.output)

    def test_rodar_sem_telegram_ainda_coleta_commits_e_sai_1(self):
        r = self._rodar("rodar", env={"HUGGSOS_TELEGRAM_CHAT": "", "HUGGSOS_REPOS": ""})
        self.assertEqual(r.exit_code, 1, r.output)
        self.assertIn("commits: 0 novos", r.output)
        self.assertIn("sugestões novas: 0", r.output)

if __name__ == "__main__":
    unittest.main()
