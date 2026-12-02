"""Perfis fora do repositório (ADR-008): BRAIN_PROFILES_DIR aponta o diretório de perfis."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import config
from core.geracao import ligacao
from core.local_tasks import profile as perfil_mod
from core.local_tasks.profile import ProfileNotFound, load_profile

PERFIL_MINIMO = "name: pessoal\nlabels:\n  type: [daily]\n"


def _ambiente(**valores):
    limpo = {k: v for k, v in os.environ.items() if k != "BRAIN_PROFILES_DIR"}
    limpo.update(valores)
    return mock.patch.dict(os.environ, limpo, clear=True)


class TestConfigPerfis(unittest.TestCase):
    def test_padrao_e_profiles_na_raiz(self):
        with _ambiente():
            self.assertEqual(config.Settings().profiles_dir, config.BASE_DIR / "profiles")

    def test_variavel_vazia_vale_o_padrao(self):
        with _ambiente(BRAIN_PROFILES_DIR=""):
            self.assertEqual(config.Settings().profiles_dir, config.BASE_DIR / "profiles")

    def test_relativo_resolve_na_raiz(self):
        with _ambiente(BRAIN_PROFILES_DIR="perfis-privados"):
            self.assertEqual(config.Settings().profiles_dir, config.BASE_DIR / "perfis-privados")

    def test_absoluto_e_respeitado(self):
        alvo = str(config.BASE_DIR.parent / "privado" / "perfis")
        with _ambiente(BRAIN_PROFILES_DIR=alvo):
            self.assertEqual(str(config.Settings().profiles_dir), alvo)


class TestPerfilExterno(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        (self.dir / "pessoal").mkdir()
        (self.dir / "pessoal" / "profile.yaml").write_text(PERFIL_MINIMO, encoding="utf-8")

    def tearDown(self):
        self._tmp.cleanup()

    def test_load_profile_le_do_diretorio_configurado(self):
        with mock.patch.object(perfil_mod, "PROFILES_DIR", self.dir):
            self.assertEqual(load_profile("pessoal").name, "pessoal")

    def test_perfil_do_repositorio_nao_aparece_no_diretorio_externo(self):
        with mock.patch.object(perfil_mod, "PROFILES_DIR", self.dir):
            with self.assertRaises(ProfileNotFound):
                load_profile("example")

    def test_nome_invalido_e_recusado_no_diretorio_externo(self):
        with mock.patch.object(perfil_mod, "PROFILES_DIR", self.dir):
            for nome in ("../pessoal", "Pessoal", ""):
                with self.assertRaises(ProfileNotFound, msg=nome):
                    load_profile(nome)

    def test_catalogo_de_produtos_segue_o_diretorio_configurado(self):
        with mock.patch.object(perfil_mod, "PROFILES_DIR", self.dir):
            self.assertEqual(ligacao.caminho_produtos("pessoal"), self.dir / "pessoal" / "produtos.yaml")


if __name__ == "__main__":
    unittest.main()
