import type { PontoDeCusto } from "./api/tipos.ts";

const DIA = 86_400_000;
const fmt = (ms: number) => new Date(ms).toISOString().slice(0, 10);

// Uma linha por dia da janela [hoje - dias + 1, hoje]; dia sem registro vale 0 e registros do mesmo dia somam.
export function serieDeCusto(historico: PontoDeCusto[], hoje: string, dias = 30): Array<{ dia: string; gasto: number }> {
  const fim = Date.parse(`${hoje.slice(0, 10)}T00:00:00Z`);
  const porDia = new Map<string, number>();
  for (const h of historico) porDia.set(h.dia.slice(0, 10), (porDia.get(h.dia.slice(0, 10)) ?? 0) + h.gasto);
  return Array.from({ length: dias }, (_, i) => {
    const dia = fmt(fim - (dias - 1 - i) * DIA);
    return { dia, gasto: porDia.get(dia) ?? 0 };
  });
}
