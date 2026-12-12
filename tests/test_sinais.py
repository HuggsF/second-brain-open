"""Canal de sinais: uma mensagem por linha nova, sem duplicar em leitura repetida."""
import tempfile
import unittest
from pathlib import Path

from core import sinais
from core.avisos import AvisoFalhou, AvisoIncerto

CAB = list(sinais.COLUNAS)
L2 = ["2026-12-11 21:36", "muse", "hugo", "👍 recebido e registrado", "Canal criado", "", "sim"]
L3 = ["2026-12-11 21:51", "duet", "hugo", "❌ bloqueado esperando decisão do Hugo", "x" * 120, "", "sim"]


class SinaisTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.estado = Path(tmp.name) / "estado"
        self.enviadas = []

    def test_texto(self):
        self.assertEqual(sinais.texto(2, dict(zip(CAB, L2))),
                         "👍 recebido e registrado Muse para Hugo — Canal criado (21:36 Recife). "
                         "Registro na planilha pessoal, linha 2.")
        self.assertIn("x" * 79 + "…", sinais.texto(3, dict(zip(CAB, L3))))

    def test_primeira_rodada_sem_estado_so_marca(self):
        self.assertEqual(sinais.avisar(sinais.linhas([CAB, L2, L3]), self.estado, self.enviadas.append), [])
        self.assertEqual(self.enviadas, [])
        self.assertEqual(sinais.ler_estado(self.estado), 3)

    def test_linha_nova_uma_vez(self):
        sinais.avisar(sinais.linhas([CAB, L2]), self.estado, self.enviadas.append)
        sinais.avisar(sinais.linhas([CAB, L2, L3]), self.estado, self.enviadas.append)
        sinais.avisar(sinais.linhas([CAB, L2, L3]), self.estado, self.enviadas.append)
        self.assertEqual(len(self.enviadas), 1)
        self.assertTrue(self.enviadas[0].endswith("linha 3."))

    def test_falha_nao_avanca_incerto_avanca(self):
        sinais.gravar_estado(self.estado, 1)

        def falha(_):
            raise AvisoFalhou("x")
        with self.assertRaises(AvisoFalhou):
            sinais.avisar(sinais.linhas([CAB, L2]), self.estado, falha)
        self.assertEqual(sinais.ler_estado(self.estado), 1)

        def incerto(_):
            raise AvisoIncerto("x")
        with self.assertRaises(AvisoIncerto):
            sinais.avisar(sinais.linhas([CAB, L2]), self.estado, incerto)
        self.assertEqual(sinais.ler_estado(self.estado), 2)

    def test_cabecalho_errado(self):
        with self.assertRaises(sinais.LeituraFalhou):
            sinais.linhas([["a", "b"], ["1", "2"]])


if __name__ == "__main__":
    unittest.main()
