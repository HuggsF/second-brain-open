import { useLocation } from "react-router";
import { ROTAS } from "../rotas.ts";
import type { Eu } from "../api/tipos.ts";

const NOMES_PAPEL = { mantenedor: "Mantenedor", colaboradora: "Colaboradora" } as const;

export function Topbar({ eu }: { eu: Eu }) {
  const base = "/" + useLocation().pathname.split("/")[1];
  const secao = ROTAS.find((r) => r.menu && r.padrao === base)?.menu?.rotulo ?? "";
  return (
    <header className="flex h-11 shrink-0 items-center justify-between px-8">
      <span className="rotulo-secao">{secao}</span>
      <span className="flex items-center gap-2.5 rounded-full px-2 py-1 text-[13px] text-grafite">
        <span className="grid size-7 place-items-center rounded-full bg-white/10 text-[12px] font-semibold text-tinta" aria-hidden="true">
          {NOMES_PAPEL[eu.papel][0]}
        </span>
        {NOMES_PAPEL[eu.papel]}
      </span>
    </header>
  );
}
