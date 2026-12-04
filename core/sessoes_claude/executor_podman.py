"""Executor real das sessões: roda o argv (`podman run ...`) sem shell e devolve as linhas da saída."""
from __future__ import annotations

import subprocess
import threading
from collections import deque
from typing import Callable, Iterator

MAX_STDERR = 500
ESPERA_S = 5


class ProcessoFalhou(Exception):
    pass


class ExecutorPodman:
    def __init__(self, executar: Callable = subprocess.run) -> None:
        self.executar = executar

    def rodar(self, argv: list[str], env: dict[str, str] | None) -> Iterator[str]:
        proc = subprocess.Popen(argv, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                encoding="utf-8", errors="replace")
        cauda: deque[str] = deque(maxlen=200)  # lido numa thread: stderr cheio não trava o stdout
        leitor = threading.Thread(target=lambda: cauda.extend(proc.stderr), daemon=True)
        leitor.start()
        try:
            for linha in proc.stdout:
                yield linha.rstrip("\r\n")
            codigo = proc.wait()
        finally:  # fim da saída, erro ou quem consome fechou o gerador
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=ESPERA_S)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
            leitor.join(timeout=ESPERA_S)
            proc.stdout.close()
            proc.stderr.close()
        if codigo != 0:
            raise ProcessoFalhou(f"saiu com {codigo}: {''.join(cauda).strip()[-MAX_STDERR:]}")

    def parar(self, nome: str) -> None:
        # código diferente de zero (contêiner que já não existe) não é erro
        self.executar(["podman", "stop", "-t", str(ESPERA_S), nome], capture_output=True, timeout=30, check=False)
