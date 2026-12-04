"""Chat do painel: responde com o que a base achou, sem ação e sem streaming."""
from __future__ import annotations

from typing import Any, Dict, Iterable, Optional

from core.acesso import Identidade
from core.retriever import BrainRetriever, gerador_do_perfil


def responder(pergunta: str, contexto: Optional[str], ident: Identidade, *, retriever=None,
              pastas: Iterable[str] = ()) -> Dict[str, Any]:
    """`pastas`: pastas (relativas ao vault) dos projetos visíveis; quem não é mantenedor só busca nelas."""
    # o custo entra uma vez no orçamento, já como `papel:<papel>` (é o que o teto do papel soma)
    retriever = retriever or BrainRetriever(generator=gerador_do_perfil(f"papel:{ident.papel}"))
    aceita = None
    if ident.papel != "mantenedor":
        prefixos = tuple(p.strip("/").replace("\\", "/") + "/" for p in pastas)
        aceita = lambda caminho: caminho.replace("\\", "/").startswith(prefixos)  # noqa: E731
    texto = f"{contexto}\n\n{pergunta}" if contexto else pergunta
    r = retriever.answer(texto, aceita=aceita)
    fontes = [{"file_path": s["file_path"], "doc_title": s["doc_title"], "section": s["section"]}
              for s in r["sources"]]
    return {"resposta": r["answer"], "fontes": fontes, "custo_usd": r["cost_usd"], "status": r["status"]}
