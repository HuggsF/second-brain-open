import { NavLink } from "react-router";
import {
  Home, Inbox, StickyNote, Search, FolderKanban, ListTodo, Activity, Coins, LifeBuoy, Paperclip, Terminal,
  ChevronsLeft, ChevronsRight, type LucideIcon,
} from "lucide-react";
import type { Icone } from "../rotas.ts";
import { menuDo } from "../rotas.ts";
import type { Papel } from "../api/tipos.ts";

const ICONES: Record<Icone, LucideIcon> = {
  inicio: Home, caixa: Inbox, notas: StickyNote, busca: Search, projetos: FolderKanban, demandas: ListTodo,
  atuando: Activity, custo: Coins, chamados: LifeBuoy, artefatos: Paperclip, execucoes: Terminal,
};

interface Props { papel: Papel; fechado: boolean; aoAlternar: () => void }

export function Rail({ papel, fechado, aoAlternar }: Props) {
  return (
    <aside
      className={`fixed inset-y-0 left-0 z-20 flex flex-col border-r border-linha bg-folha transition-[width] duration-200 ${fechado ? "w-trilho-fechado" : "w-trilho"}`}
    >
      <div className={`flex h-20 items-center gap-3 ${fechado ? "justify-center" : "px-5"}`}>
        <span className="grid size-10 shrink-0 place-items-center rounded-lg bg-carimbo font-titulo text-lg font-extrabold text-folha" aria-hidden="true">H</span>
        {!fechado && <span className="font-titulo text-lg font-extrabold tracking-tight text-tinta">HuggsOS</span>}
      </div>
      <nav className="flex-1 space-y-1 overflow-y-auto px-2 py-2" aria-label="Menu principal">
        {menuDo(papel).map((item) => {
          const Icone = ICONES[item.icone];
          return (
            <NavLink
              key={item.caminho}
              to={item.caminho}
              end={item.caminho === "/"}
              title={fechado ? item.rotulo : undefined}
              className={({ isActive }) =>
                `flex min-h-11 items-center rounded-lg text-[15px] font-semibold transition-colors ${fechado ? "justify-center" : "gap-3 px-4"} ${
                  isActive ? "bg-carimbo-claro text-carimbo" : "text-grafite hover:bg-papel hover:text-tinta"
                }`
              }
            >
              <Icone className="size-[18px] shrink-0" aria-hidden="true" />
              {fechado ? <span className="sr-only">{item.rotulo}</span> : <span className="truncate">{item.rotulo}</span>}
            </NavLink>
          );
        })}
      </nav>
      <button
        onClick={aoAlternar}
        aria-label={fechado ? "Expandir menu" : "Recolher menu"}
        className="m-2 flex min-h-11 items-center justify-center gap-3 rounded-lg text-[15px] text-grafite hover:bg-papel"
      >
        {fechado ? <ChevronsRight className="size-[18px]" aria-hidden="true" /> : <><ChevronsLeft className="size-[18px]" aria-hidden="true" /><span>Recolher</span></>}
      </button>
    </aside>
  );
}
