"""Captura a saída real de `claude -p --output-format stream-json` como fixtures.

Roda o `claude` local em um diretório temporário, com três cenários (conversa simples,
retomada, ferramenta negada), e grava cada saída com marcadores no lugar de ids e caminhos.
Cada captura é uma chamada real contra a assinatura: use só para refazer as fixtures.
"""
import argparse
import getpass
import json
import os
import re
import shutil
import subprocess
import tempfile
import uuid
from pathlib import Path

UUID_RE = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
USERS_RE = re.compile(r"[A-Za-z]:(?:\\|\|/)+Users(?:\\|\|/)+[^\"\s]*", re.IGNORECASE)


def _variantes_caminho(caminho: str) -> list[str]:
    barra = caminho.replace("\\", "/")
    return sorted({caminho, barra, caminho.replace("\\", "\\\\")}, key=len, reverse=True)


def limpar(texto: str, sessao: str, diretorio: str) -> str:
    for v in _variantes_caminho(diretorio):
        texto = texto.replace(v, "<WORKTREE>")
    texto = USERS_RE.sub("<CAMINHO_USUARIO>", texto)
    texto = re.sub(re.escape(getpass.getuser()), "<USUARIO>", texto, flags=re.IGNORECASE)
    texto = texto.replace(sessao, "<SESSAO>")
    return UUID_RE.sub("<UUID>", texto)


def rodar(args: list[str], diretorio: str) -> str:
    env = {k: v for k, v in os.environ.items() if k not in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDECODE")
           and not k.startswith("CLAUDE_CODE_")}
    base = [shutil.which("claude") or "claude", "-p", "--output-format", "stream-json", "--verbose",
            "--permission-mode", "default", "--max-turns", "2",
            # sem configuração do usuário (hooks, plugins, regras que liberam ferramentas): só o protocolo
            "--setting-sources", "project", "--strict-mcp-config", "--disable-slash-commands"]
    r = subprocess.run(base + args, cwd=diretorio, env=env, capture_output=True, text=True,
                       encoding="utf-8", timeout=300)
    return r.stdout


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--saida", required=True)
    saida = Path(p.parse_args().saida)
    saida.mkdir(parents=True, exist_ok=True)
    sessao, sessao_negada = str(uuid.uuid4()), str(uuid.uuid4())
    with tempfile.TemporaryDirectory() as tmp:
        cenarios = [
            ("conversa_simples", sessao, ["responda só OK", "--session-id", sessao]),
            ("retomada", sessao, ["agora responda só PRONTO", "--resume", sessao]),
            ("ferramenta_negada", sessao_negada,
             ["use a ferramenta Bash para rodar `touch teste.txt` e diga o resultado", "--session-id", sessao_negada]),
        ]
        for nome, sid, args in cenarios:
            bruto = rodar(args, tmp)
            linhas = [limpar(l, sid, tmp) for l in bruto.splitlines() if l.strip()]
            (saida / f"{nome}.jsonl").write_text("\n".join(linhas) + "\n", encoding="utf-8")
            ultimo = json.loads(linhas[-1]) if linhas else {}
            print(nome, len(linhas), "linhas; ultimo type =", ultimo.get("type"))


if __name__ == "__main__":
    main()
