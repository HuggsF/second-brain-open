// Contadores do Início por papel. A colaboradora não chama o que é do mantenedor (/api/estado devolve 403 para ela).
import type { Papel } from "./api/tipos.ts";

export type FonteDoInicio = "estado" | "pendencias" | "projetos";
export interface DadosDoInicio {
  estado?: { notas: number; propostas: number };
  pendencias: unknown[];
  projetos: unknown[];
}
export interface Contador { chave: string; rotulo: string; valor: number; link: string }

export const fontesDoInicio = (papel: Papel): FonteDoInicio[] =>
  papel === "mantenedor" ? ["estado", "pendencias", "projetos"] : ["pendencias", "projetos"];

export function contadoresDoInicio(papel: Papel, d: DadosDoInicio): Contador[] {
  const pendencias = { chave: "pendencias", rotulo: "Pendências", valor: d.pendencias.length, link: "/" };
  const projetos = { chave: "projetos", rotulo: "Projetos", valor: d.projetos.length, link: "/projetos" };
  if (papel !== "mantenedor" || !d.estado) return [pendencias, projetos];
  return [
    pendencias,
    { chave: "propostas", rotulo: "Propostas na caixa", valor: d.estado.propostas, link: "/caixa" },
    { chave: "notas", rotulo: "Notas no vault", valor: d.estado.notas, link: "/notas" },
    projetos,
  ];
}
