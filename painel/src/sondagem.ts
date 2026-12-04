// Envolve uma rodada de consulta: se a anterior ainda não terminou, pula; erro não escapa (fica o último estado bom).
export function semSobrepor(rodada: () => Promise<unknown>): () => Promise<void> {
  let emVoo = false;
  return async () => {
    if (emVoo) return;
    emVoo = true;
    try { await rodada(); } catch { /* a faixa mostra o último estado bom */ } finally { emVoo = false; }
  };
}
