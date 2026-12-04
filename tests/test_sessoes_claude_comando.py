"""O argv do `podman run` de uma mensagem da sessão do Claude Code."""
from pathlib import Path, PurePosixPath

from core.sessoes_claude.comando import Montagens, comando

TOKEN = "sk-ant-oat01-valor-falso-de-teste"
SID = "11111111-2222-3333-4444-555555555555"


def _argv(primeira=True, mensagem="oi"):
    m = Montagens(Path("/srv/huggsos/sessoes/worktrees") / SID, Path("/srv/huggsos/sessoes/estado") / SID,
                  Path("/srv/huggsos/sessoes/sockets"))
    return comando(SID, m, mensagem, primeira=primeira, imagem="localhost/huggsos-claude:1",
                   ferramentas=["Read", "Grep"], mcp_config=PurePosixPath("/sockets/mcp.json"), tempo_max=1800)


def _junto(argv):
    return " ".join(argv)


def test_flags_obrigatorias():
    argv = _argv()
    assert argv[:4] == ["podman", "run", "--rm", "-i"]
    assert argv[argv.index("--name") + 1] == f"huggsos-claude-{SID}"
    for flag in ("--strict-mcp-config", "--verbose", "--cap-drop=ALL", "--read-only",
                 "--security-opt=no-new-privileges", "--disable-slash-commands"):
        assert flag in argv, flag
    assert argv[argv.index("--output-format") + 1] == "stream-json"
    assert argv[argv.index("--setting-sources") + 1] == "project"
    assert argv[argv.index("--mcp-config") + 1] == "/sockets/mcp.json"
    assert argv[argv.index("-w") + 1] == "/trabalho"
    assert "--user=1000:1000" in argv and "--userns=keep-id:uid=1000,gid=1000" in argv and "--userns=keep-id" not in argv  # usuário sem privilégio (trabalho, uid 1000)
    assert argv.index("--user=1000:1000") < argv.index("localhost/huggsos-claude:1")
    assert "CLAUDE_CONFIG_DIR=/estado" in argv
    assert argv[argv.index("HOME=/estado") - 1] == "-e"  # home só de leitura quebra o Claude Code
    assert argv[argv.index("--timeout") + 1] == "1800" and argv.index("--timeout") < argv.index("localhost/huggsos-claude:1")
    assert argv[argv.index("--allowedTools") + 1] == "Read,Grep"
    claude = argv.index("claude")
    assert argv[claude - 1] == "localhost/huggsos-claude:1" and argv[claude + 1] == "-p"


def test_limites_de_memoria_e_cpu(monkeypatch):
    monkeypatch.delenv("HUGGSOS_CLAUDE_MEMORIA", raising=False)
    monkeypatch.delenv("HUGGSOS_CLAUDE_CPUS", raising=False)
    argv = _argv()
    assert "--memory=2g" in argv and "--cpus=1" in argv
    monkeypatch.setenv("HUGGSOS_CLAUDE_MEMORIA", "4g")
    monkeypatch.setenv("HUGGSOS_CLAUDE_CPUS", "2")
    argv = _argv()
    assert "--memory=4g" in argv and "--cpus=2" in argv


def test_so_tres_montagens():
    argv = _argv()
    montagens = [argv[i + 1] for i, a in enumerate(argv) if a == "-v"]
    assert len(montagens) == 3
    assert [m.split(":")[-2] if m.endswith(":ro") else m.split(":")[-1] for m in montagens] == \
        ["/trabalho", "/estado", "/sockets"]
    assert montagens[2].endswith(":/sockets:ro")
    for m in montagens:
        for proibido in ("runtime", ".ssh", "docker.sock", "podman.sock", ".db"):
            assert proibido not in m
    assert not any(a.startswith(("--volume", "--mount")) for a in argv)


def test_sem_bare_e_sem_chave_de_api():
    junto = _junto(_argv())
    assert "--bare" not in junto
    assert "ANTHROPIC_API_KEY" not in junto


def test_primeira_usa_session_id_e_seguintes_resume():
    primeira, seguinte = _argv(primeira=True), _argv(primeira=False)
    assert primeira[primeira.index("--session-id") + 1] == SID and "--resume" not in primeira
    assert seguinte[seguinte.index("--resume") + 1] == SID and "--session-id" not in seguinte


def test_mensagem_vem_depois_de_duplo_traco():
    argv = _argv(mensagem="--dangerously-skip-permissions")
    assert argv[-2:] == ["--", "--dangerously-skip-permissions"]


def test_token_so_pelo_nome(monkeypatch):
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", TOKEN)
    argv = _argv()
    assert argv[argv.index("CLAUDE_CODE_OAUTH_TOKEN") - 1] == "-e"
    assert TOKEN not in _junto(argv)
