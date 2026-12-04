"""Testes estáticos da imagem do Claude Code e do instalador do lançador (nada roda no VPS)."""
import re
import shutil
import subprocess
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
CONTAINERFILE = (RAIZ / "deploy" / "claude" / "Containerfile").read_text(encoding="utf-8")
SCRIPT = (RAIZ / "scripts" / "instalar-lancador.sh").read_text(encoding="utf-8")


def test_containerfile_fixa_versao():
    linhas = [l for l in CONTAINERFILE.splitlines() if "claude.ai/install.sh" in l]
    assert linhas and all(re.search(r"bash -s \d+\.\d+\.\d+$", l.strip()) for l in linhas)


def test_containerfile_usuario_sem_root():
    assert re.search(r"^USER trabalho$", CONTAINERFILE, re.M)
    assert "--uid 1000" in CONTAINERFILE


def test_containerfile_sem_chave():
    assert "ANTHROPIC" not in CONTAINERFILE and "TOKEN=" not in CONTAINERFILE


def test_script_nao_toca_firewall():
    for proibido in ("ufw", "iptables", "nft", "0.0.0.0"):
        assert proibido not in SCRIPT


def test_unidade_sem_grupo_docker():
    assert not re.search(r"docker", SCRIPT)


def test_unidade_le_o_token_so_pela_credencial():
    assert "LoadCredential=claude-token:/srv/huggsos/runtime/claude-token" in SCRIPT
    assert "NoNewPrivileges=yes" in SCRIPT
    assert "ReadOnlyPaths=/srv/huggsos/runtime" not in SCRIPT
    assert "InaccessiblePaths=/srv/huggsos/runtime" in SCRIPT


def test_mcp_json_vazio():
    import json
    assert json.loads((RAIZ / "deploy" / "claude" / "mcp.json").read_text(encoding="utf-8")) == {"mcpServers": {}}


@pytest.mark.skipif(not shutil.which("bash"), reason="sem bash")
def test_script_passa_bash_n():
    r = subprocess.run(["bash", "-n", str(RAIZ / "scripts" / "instalar-lancador.sh")], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


def test_unidade_aquece_o_userns_fora_do_nnp_e_confere_a_imagem():
    assert re.search(r"ExecStartPre=\+/usr/sbin/runuser -u huggsos-lancador -- env HOME=\S+ "
                     r"XDG_RUNTIME_DIR=/run/user/\S+ podman system migrate", SCRIPT)
    assert "como podman run --rm localhost/huggsos-claude:latest true" in SCRIPT


def test_script_exige_podman_4_3():
    assert "podman version --format '{{.Client.Version}}'" in SCRIPT and "4.3" in SCRIPT


def test_subuid_sem_faixa_fixa():
    assert "200000" not in SCRIPT and "65536" in SCRIPT


def test_unidade_umask_0077():
    assert "UMask=0077" in SCRIPT and "UMask=0007" not in SCRIPT


def test_script_instala_dbus_user_session():
    assert 'dpkg -s dbus-user-session >/dev/null 2>&1 || precisa="$precisa dbus-user-session"' in SCRIPT
