"""Prompts dos donos: o arquivo existe, cita os campos que o portão confere e é curto."""
from pathlib import Path

RAIZ = Path(__file__).parents[1] / "agentes"


def test_instrucoes_do_esteira():
    texto = (RAIZ / "esteira" / "instrucoes.md").read_text(encoding="utf-8")
    for nome in ("achado", "plano", "criterio_sucesso", "teste_reproducao", "evidencia"):
        assert nome in texto, nome
    assert len(texto) < 4000
