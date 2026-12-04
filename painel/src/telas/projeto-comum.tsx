import { NOMES_SITUACAO } from "../quadro.ts";

const COR_SITUACAO: Record<string, string> = {
  verde: "bg-green-100 text-green-900",
  ambar: "bg-amber-100 text-amber-900",
  vermelho: "bg-red-100 text-alerta",
};

export function Situacao({ valor }: { valor: string }) {
  return (
    <span className={`rounded-full px-2 py-0.5 text-xs font-semibold ${COR_SITUACAO[valor] || "bg-papel text-grafite"}`}>
      {NOMES_SITUACAO[valor as keyof typeof NOMES_SITUACAO] || valor}
    </span>
  );
}
