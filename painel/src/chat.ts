// Lógica pura do chat: o que vai no pedido, o que cada erro significa e os limites da pergunta.
export const LIMITE_PERGUNTA = 4000;

export function conferirPergunta(texto: string): string | null {
  if (!texto.trim()) return "Escreva uma pergunta.";
  if (texto.length > LIMITE_PERGUNTA) return `A pergunta passa de ${LIMITE_PERGUNTA} caracteres.`;
  return null;
}

export function corpoDoPedido(pergunta: string, demanda?: string): { pergunta: string; demanda?: string } {
  const corpo: { pergunta: string; demanda?: string } = { pergunta: pergunta.trim() };
  if (demanda) corpo.demanda = demanda;
  return corpo;
}

export function mensagemDeErro(erro: { status?: number; message?: string }): { texto: string; bloqueia: boolean } {
  if (erro.status === 429) return { texto: "Limite diário do chat atingido", bloqueia: true };
  if (erro.status === 400 && erro.message) return { texto: erro.message, bloqueia: false };
  return { texto: "Não foi possível obter a resposta agora. Tente de novo.", bloqueia: false };
}

export function formatarCusto(usd: number): string {
  return "US$ " + usd.toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 5 });
}
