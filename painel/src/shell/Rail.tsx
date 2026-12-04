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

function Marca({ fechado }: { fechado: boolean }) {
  return (
    <div className={`flex h-[86px] items-center ${fechado ? "justify-center" : "gap-3 px-5"}`}>
      <span className="vidro relative grid size-11 shrink-0 place-items-center rounded-xl font-titulo text-lg font-extrabold text-tinta" aria-hidden="true">
        H<span className="ponto ponto-vivo absolute right-1.5 top-1.5" />
      </span>
      {!fechado && (
        <span className="min-w-0">
          <span className="block truncate font-titulo text-[15px] font-extrabold tracking-tight text-tinta">HuggsOS</span>
          <span className="block text-[11px] uppercase tracking-[0.16em] text-grafite">sistema pessoal</span>
        </span>
      )}
    </div>
  );
}

// Trilho transparente sobre o fundo vivo, sem borda: o item ativo ganha vidro e ícone aceso.
export function Rail({ papel, fechado, aoAlternar }: Props) {
  return (
    <aside className={`fixed inset-y-0 left-0 z-20 flex flex-col transition-[width] duration-300 ${fechado ? "w-trilho-fechado" : "w-trilho"}`}>
      <Marca fechado={fechado} />
      <nav className="flex-1 space-y-1 overflow-y-auto px-2 py-4" aria-label="Menu principal">
        {menuDo(papel).map((item) => {
          const Icone = ICONES[item.icone];
          return (
            <NavLink
              key={item.caminho}
              to={item.caminho}
              end={item.caminho === "/"}
              title={fechado ? item.rotulo : undefined}
              className={({ isActive }) =>
                `group flex min-h-[42px] items-center rounded-[9px] text-[14px] font-medium transition-colors ${fechado ? "justify-center" : "gap-3 px-5"} ${
                  isActive ? "bg-white/[0.08] font-semibold text-tinta" : "text-grafite hover:bg-white/[0.05] hover:text-tinta"
                }`
              }
            >
              {({ isActive }) => (
                <>
                  <Icone className={`size-[18px] shrink-0 ${isActive ? "text-carimbo drop-shadow-[0_0_6px_rgb(88_166_255/0.6)]" : ""}`} aria-hidden="true" />
                  {fechado ? <span className="sr-only">{item.rotulo}</span> : <span className="truncate">{item.rotulo}</span>}
                </>
              )}
            </NavLink>
          );
        })}
      </nav>
      <div className="border-t border-white/[0.06] px-2 py-3">
        <button
          onClick={aoAlternar}
          aria-label={fechado ? "Expandir menu" : "Recolher menu"}
          className={`flex min-h-10 w-full items-center rounded-[9px] px-3 text-sm text-grafite transition-colors hover:bg-white/[0.05] hover:text-tinta ${fechado ? "justify-center" : "gap-3"}`}
        >
          {fechado ? <ChevronsRight className="size-[18px]" aria-hidden="true" /> : <><ChevronsLeft className="size-[18px]" aria-hidden="true" /><span>Recolher</span></>}
        </button>
      </div>
    </aside>
  );
}
