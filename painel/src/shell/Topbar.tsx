import { useLocation } from "react-router";
import { ROTAS } from "../rotas.ts";
import type { Eu } from "../api/tipos.ts";

const NOMES_PAPEL = { mantenedor: "Mantenedor", colaboradora: "Colaboradora" } as const;

export function Topbar({ eu }: { eu: Eu }) {
  const base = "/" + useLocation().pathname.split("/")[1];
  const secao = ROTAS.find((r) => r.menu && r.padrao === base)?.menu?.rotulo ?? "";
  return (
    <header className="flex h-14 shrink-0 items-center justify-between px-8">
      <span className="text-[13px] font-bold uppercase tracking-[0.12em] text-grafite">{secao}</span>
      <span className="flex items-center gap-2 text-[13px] text-grafite">
        <span className="grid size-7 place-items-center rounded-full bg-carimbo-claro font-semibold text-carimbo" aria-hidden="true">
          {NOMES_PAPEL[eu.papel][0]}
        </span>
        {NOMES_PAPEL[eu.papel]}
      </span>
    </header>
  );
}
