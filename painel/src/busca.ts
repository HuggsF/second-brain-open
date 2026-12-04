// Onde um resultado de busca abre. /api/nota devolve 404 para o que o índice guarda como `fichas/<slug>/...`,
// então essas páginas levam ao projeto em vez de a um link quebrado.
export type DestinoDaFonte = { tipo: "nota"; caminho: string } | { tipo: "projeto"; slug: string } | { tipo: "nenhum" };

export function destinoDaFonte(caminho: string): DestinoDaFonte {
  if (!caminho) return { tipo: "nenhum" };
  if (caminho.startsWith("fichas/")) {
    const slug = caminho.split("/")[1];
    return slug ? { tipo: "projeto", slug } : { tipo: "nenhum" };
  }
  return { tipo: "nota", caminho };
}
