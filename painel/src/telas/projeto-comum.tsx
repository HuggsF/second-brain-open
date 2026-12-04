import { NOMES_SITUACAO } from "../quadro.ts";

const COR_SITUACAO: Record<string, string> = {
  verde: "bg-emerald-500/15 text-emerald-300",
  ambar: "bg-amber-500/15 text-amber-300",
  vermelho: "bg-red-500/15 text-alerta",
};

export function Situacao({ valor }: { valor: string }) {
  return (
    <span className={`rounded-full px-2 py-0.5 text-xs font-semibold ${COR_SITUACAO[valor] || "bg-papel text-grafite"}`}>
      {NOMES_SITUACAO[valor as keyof typeof NOMES_SITUACAO] || valor}
    </span>
  );
}
