"""Cliente do lançador: manda um pedido pelo socket Unix e devolve as linhas da resposta até `fim` ou `erro`."""
from __future__ import annotations

import json
import socket
from pathlib import Path
from typing import Iterator


def pedir(caminho_socket: Path, pedido: dict) -> Iterator[dict]:
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as con:
        con.connect(str(caminho_socket))
        with con.makefile("rwb") as f:
            f.write(json.dumps(pedido, ensure_ascii=False).encode("utf-8") + b"\n")
            f.flush()
            for linha in f:
                resposta = json.loads(linha)
                yield resposta
                if "fim" in resposta or "erro" in resposta:
                    return
