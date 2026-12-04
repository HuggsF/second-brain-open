import getpass
import json
import re
from pathlib import Path

import pytest

PASTA = Path(__file__).parent / "fixtures" / "claude_stream"
FIXTURES = sorted(PASTA.glob("*.jsonl"))
UUID_RE = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
PROIBIDOS = [getpass.getuser().lower(), r"c:\users", r"c:\\users", "c:/users", "sk-ant", "oauth"]


def test_tres_fixtures_existem():
    assert [f.stem for f in FIXTURES] == ["conversa_simples", "ferramenta_negada", "retomada"]


@pytest.mark.parametrize("fixture", FIXTURES, ids=lambda f: f.stem)
def test_fixtures_terminam_em_result(fixture):
    linhas = fixture.read_text(encoding="utf-8").splitlines()
    assert json.loads(linhas[0])["subtype"] == "init"
    assert json.loads(linhas[-1])["type"] == "result"


@pytest.mark.parametrize("fixture", FIXTURES, ids=lambda f: f.stem)
def test_fixtures_sem_dado_pessoal(fixture):
    for linha in fixture.read_text(encoding="utf-8").splitlines():
        json.loads(linha)
        minuscula = linha.lower()
        for proibido in PROIBIDOS:
            assert proibido not in minuscula, proibido
        assert not UUID_RE.search(linha)
