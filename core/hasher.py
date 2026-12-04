import hashlib
from pathlib import Path


def calculate_file_hash(file_path: Path) -> str:
    hasher = hashlib.sha256()
    with open(file_path, "rb") as f:
        while chunk := f.read(65536):
            hasher.update(chunk)
    return hasher.hexdigest()


class ColisaoDeFichas(ValueError):
    """Nota do vault em `fichas/` com as fichas fora dele: a chave dela no índice seria a de uma ficha."""


def arquivos_indexados(vault_dir: Path, fichas_dir: Path | None = None) -> list[tuple[str, Path]]:
    """`(caminho no índice, arquivo)` do vault e, com `fichas_dir` fora dele, das fichas como `fichas/<slug>/...`."""
    from core.vault_docs import PREFIXO_FICHAS, fichas_fora
    itens = [(p.relative_to(vault_dir).as_posix(), p) for p in sorted(vault_dir.rglob("*.md"))]
    fora = fichas_fora(vault_dir, fichas_dir)
    if fora is not None:
        # falha em vez de pular: pular apagaria a nota do índice sem ninguém ver; indexar a deixaria passar por ficha
        colididas = [chave for chave, _ in itens if chave.startswith(PREFIXO_FICHAS)]
        if colididas:
            raise ColisaoDeFichas(
                f"notas do vault em '{PREFIXO_FICHAS}' com as fichas fora dele; mova-as de pasta: {', '.join(colididas)}")
        itens += [(PREFIXO_FICHAS + p.relative_to(fora).as_posix(), p) for p in sorted(fora.rglob("*.md"))
                  if not p.relative_to(fora).parts[0].startswith("_")]  # `_modelos` são modelos, não conhecimento
    return itens


def diferenca(vault_dir: Path, manifesto: dict[str, str],
              fichas_dir: Path | None = None) -> tuple[list[Path], list[Path], list[str]]:
    """Compara o vault com o manifesto do índice.

    Devolve `(novos, modificados, removidos)`: caminhos de arquivos novos e modificados e
    caminhos relativos (com `/`) das notas que saíram do vault.
    """
    novos: list[Path] = []
    modificados: list[Path] = []
    presentes: set[str] = set()
    for chave, file_path in arquivos_indexados(vault_dir, fichas_dir):
        presentes.add(chave)
        if chave not in manifesto:
            novos.append(file_path)
        elif manifesto[chave] != calculate_file_hash(file_path):
            modificados.append(file_path)
    removidos = sorted(chave for chave in manifesto if chave not in presentes)
    return novos, modificados, removidos
