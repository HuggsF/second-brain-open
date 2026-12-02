"""Caixa de entrada de propostas (ADR-003 da ficha assistente-pessoal): coletores e agentes só propõem."""
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

from core import inbox

AGORA = datetime(2026, 12, 2, 18, 30, tzinfo=timezone.utc)


def _frontmatter(path: Path) -> dict:
    texto = path.read_text(encoding="utf-8")
    _, bloco, _ = texto.split("---", 2)
    return yaml.safe_load(bloco)


class TestPropor(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.vault = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_grava_em_inbox_da_origem_com_status_proposta(self):
        caminho = inbox.propor(self.vault, "whatsapp", "Decisão sobre o painel", "Fica com o HuggsOS.",
                               agora=AGORA)
        self.assertEqual(caminho.parent, self.vault / "inbox" / "whatsapp")
        self.assertEqual(caminho.name, "2026-12-02-decisao-sobre-o-painel.md")
        dados = _frontmatter(caminho)
        self.assertEqual(dados["type"], "proposta")
        self.assertEqual(dados["status"], "proposta")
        self.assertEqual(dados["origem"], "whatsapp")
        self.assertEqual(str(dados["date"]), "2026-12-02")
        self.assertEqual(dados["coletado_em"], "2026-12-02T18:30:00+00:00")
        self.assertIn("# Decisão sobre o painel", caminho.read_text(encoding="utf-8"))

    def test_trecho_de_origem_vai_numa_secao_propria(self):
        caminho = inbox.propor(self.vault, "git", "Commit", "Resumo.", trecho="linha 1\nlinha 2", agora=AGORA)
        texto = caminho.read_text(encoding="utf-8")
        self.assertIn("## Trecho de origem", texto)
        self.assertIn("> linha 1\n> linha 2", texto)

    def test_nunca_sobrescreve_proposta_existente(self):
        primeiro = inbox.propor(self.vault, "git", "Mesmo título", "a", agora=AGORA)
        segundo = inbox.propor(self.vault, "git", "Mesmo título", "b", agora=AGORA)
        self.assertNotEqual(primeiro, segundo)
        self.assertEqual(segundo.name, "2026-12-02-mesmo-titulo-2.md")
        self.assertIn("a", primeiro.read_text(encoding="utf-8"))

    def test_recusa_origem_invalida(self):
        for origem in ("../vault", "Whats App", "", "_recusadas", "a/b"):
            with self.assertRaises(inbox.PropostaRecusada, msg=origem):
                inbox.propor(self.vault, origem, "t", "c", agora=AGORA)
        self.assertFalse((self.vault / "inbox").exists() and any((self.vault / "inbox").rglob("*.md")))

    def test_recusa_titulo_vazio_ou_com_quebra_de_linha(self):
        for titulo in ("", "   ", "duas\nlinhas", "x" * 121):
            with self.assertRaises(inbox.PropostaRecusada, msg=repr(titulo)):
                inbox.propor(self.vault, "git", titulo, "c", agora=AGORA)

    def test_recusa_corpo_vazio_ou_grande_demais(self):
        for corpo in ("", "  ", "x" * (inbox.MAX_CORPO + 1)):
            with self.assertRaises(inbox.PropostaRecusada):
                inbox.propor(self.vault, "git", "t", corpo, agora=AGORA)

    def test_titulo_sem_letras_vira_slug_proposta(self):
        caminho = inbox.propor(self.vault, "git", "???", "c", agora=AGORA)
        self.assertEqual(caminho.name, "2026-12-02-proposta.md")


class TestListar(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.vault = Path(self._tmp.name)
        inbox.propor(self.vault, "whatsapp", "Primeira", "a", agora=AGORA)
        inbox.propor(self.vault, "git", "Segunda", "b", agora=AGORA + timedelta(minutes=1))
        recusada = self.vault / "inbox" / "_recusadas" / "velha.md"
        recusada.parent.mkdir(parents=True)
        recusada.write_text("---\ntype: proposta\nstatus: recusada\n---\n# Velha\n", encoding="utf-8")

    def tearDown(self):
        self._tmp.cleanup()

    def test_lista_so_pendentes_com_caminho_relativo(self):
        itens = inbox.listar(self.vault)
        self.assertEqual([i["titulo"] for i in itens], ["Segunda", "Primeira"])
        self.assertEqual(itens[0]["caminho"], "inbox/git/2026-12-02-segunda.md")
        self.assertEqual(itens[0]["origem"], "git")

    def test_filtra_por_origem(self):
        itens = inbox.listar(self.vault, origem="whatsapp")
        self.assertEqual([i["titulo"] for i in itens], ["Primeira"])

    def test_origem_invalida_no_filtro_e_recusada(self):
        with self.assertRaises(inbox.PropostaRecusada):
            inbox.listar(self.vault, origem="../")

    def test_vault_sem_inbox_devolve_lista_vazia(self):
        with tempfile.TemporaryDirectory() as vazio:
            self.assertEqual(inbox.listar(Path(vazio)), [])


if __name__ == "__main__":
    unittest.main()


class TestAprovarRecusar(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.vault = Path(self._tmp.name)
        self.proposta = inbox.propor(self.vault, "openbot", "Ideia boa", "Texto.", agora=AGORA)
        self.rel = self.proposta.relative_to(self.vault).as_posix()

    def tearDown(self):
        self._tmp.cleanup()

    def test_aprovar_move_para_o_destino_com_status_ativo(self):
        destino = inbox.aprovar(self.vault, self.rel, "decisoes")
        self.assertEqual(destino, self.vault / "decisoes" / "2026-12-02-ideia-boa.md")
        self.assertFalse(self.proposta.exists())
        dados = _frontmatter(destino)
        self.assertEqual(dados["status"], "ativo")
        self.assertEqual(dados["type"], "decisoes")
        self.assertEqual(dados["origem"], "openbot")
        self.assertEqual(inbox.listar(self.vault), [])

    def test_aprovar_nao_sobrescreve_nota_existente(self):
        (self.vault / "decisoes").mkdir()
        existente = self.vault / "decisoes" / "2026-12-02-ideia-boa.md"
        existente.write_text("original", encoding="utf-8")
        destino = inbox.aprovar(self.vault, self.rel, "decisoes")
        self.assertEqual(destino.name, "2026-12-02-ideia-boa-2.md")
        self.assertEqual(existente.read_text(encoding="utf-8"), "original")

    def test_destino_fora_da_lista_e_recusado(self):
        for destino in ("inbox", "../fora", "", "_recusadas", "Decisoes"):
            with self.assertRaises(inbox.PropostaRecusada, msg=destino):
                inbox.aprovar(self.vault, self.rel, destino)
        self.assertTrue(self.proposta.exists())

    def test_recusar_move_para_recusadas_com_status_recusada(self):
        destino = inbox.recusar(self.vault, self.rel)
        self.assertEqual(destino.parent, self.vault / "inbox" / "_recusadas")
        self.assertFalse(self.proposta.exists())
        self.assertEqual(_frontmatter(destino)["status"], "recusada")
        self.assertEqual(inbox.listar(self.vault), [])

    def test_caminho_que_nao_e_proposta_pendente_e_recusado(self):
        (self.vault / "daily").mkdir()
        (self.vault / "daily" / "a.md").write_text("---\nstatus: ativo\n---\n# A\n", encoding="utf-8")
        for caminho in ("daily/a.md", "../x.md", "inbox/openbot/nao-existe.md", "/etc/passwd"):
            with self.assertRaises(inbox.PropostaRecusada, msg=caminho):
                inbox.aprovar(self.vault, caminho, "notas")
            with self.assertRaises(inbox.PropostaRecusada, msg=caminho):
                inbox.recusar(self.vault, caminho)

    def test_proposta_ja_recusada_nao_pode_ser_aprovada(self):
        recusada = inbox.recusar(self.vault, self.rel).relative_to(self.vault).as_posix()
        with self.assertRaises(inbox.PropostaRecusada):
            inbox.aprovar(self.vault, recusada, "notas")
