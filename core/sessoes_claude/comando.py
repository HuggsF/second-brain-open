"""O argv do `podman run` que roda uma mensagem de uma sessão do Claude Code (`claude -p`) num contêiner isolado."""
import os
from dataclasses import dataclass
from pathlib import Path, PurePath


@dataclass(frozen=True)
class Montagens:
    worktree: Path
    estado: Path
    sockets: Path


def nome_conteiner(sessao_id: str) -> str:
    return f"huggsos-claude-{sessao_id}"


def comando(sessao_id: str, montagens: Montagens, mensagem: str, *, primeira: bool, imagem: str,
            ferramentas: list[str], mcp_config: PurePath, tempo_max: int) -> list[str]:
    """Só três montagens; o token entra pelo nome (`-e`), com o valor no ambiente do processo, nunca no argv."""
    argv = ["podman", "run", "--rm", "-i", "--name", nome_conteiner(sessao_id),
            "--cap-drop=ALL", "--security-opt=no-new-privileges", "--read-only",
            # o usuário `trabalho` da imagem (uid 1000); keep-id com uid=1000 mapeia o dono das montagens nele
            "--user=1000:1000", "--userns=keep-id:uid=1000,gid=1000",
            f"--memory={os.environ.get('HUGGSOS_CLAUDE_MEMORIA') or '2g'}",
            f"--cpus={os.environ.get('HUGGSOS_CLAUDE_CPUS') or '1'}",
            "--timeout", str(tempo_max),  # o podman derruba o contêiner de uma mensagem que não termina
            "-v", f"{montagens.worktree}:/trabalho", "-v", f"{montagens.estado}:/estado",
            "-v", f"{montagens.sockets}:/sockets:ro",
            "-e", "CLAUDE_CONFIG_DIR=/estado", "-e", "HOME=/estado", "-e", "CLAUDE_CODE_OAUTH_TOKEN", "-w", "/trabalho",
            imagem,
            "claude", "-p", "--output-format", "stream-json", "--verbose", "--strict-mcp-config",
            "--mcp-config", PurePath(mcp_config).as_posix(),
            # sem estas duas, hooks e configurações do usuário entram na sessão (captura da Task 1)
            "--setting-sources", "project", "--disable-slash-commands"]
    if ferramentas:
        argv += ["--allowedTools", ",".join(ferramentas)]
    argv += ["--session-id", sessao_id] if primeira else ["--resume", sessao_id]
    # a mensagem depois de "--": um texto que comece com "-" não vira flag
    return argv + ["--", mensagem]
