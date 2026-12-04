import type { Saude } from "./api/tipos.ts";

export type NivelDeSaude = "ok" | "atencao" | "critico";

// Pulso atrasado ou sistema pausado = crítico; travas hoje ou nenhum serviço batendo = atenção.
export function nivelDaSaude(s: Saude): NivelDeSaude {
  if (s.pausado || s.servicos.some((x) => x.atrasado)) return "critico";
  if (!s.servicos.length || s.travas_hoje.bloqueios + s.travas_hoje.lentas > 0) return "atencao";
  return "ok";
}

export const rotuloDoNivel = (n: NivelDeSaude): string => ({ ok: "Saudável", atencao: "Atenção", critico: "Crítico" })[n];
