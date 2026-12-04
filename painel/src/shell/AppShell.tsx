import { useEffect, useState } from "react";
import { Outlet } from "react-router";
import { Rail } from "./Rail.tsx";
import { Topbar } from "./Topbar.tsx";
import { FaixaSaude } from "../componentes/FaixaSaude.tsx";
import { BarraPendencias } from "../componentes/BarraPendencias.tsx";
import { MessageCircle } from "lucide-react";
import { PainelChat } from "../componentes/chat/PainelChat.tsx";
import { useEu } from "../stores/eu.ts";

export function AppShell() {
  const { eu, erro, carregar } = useEu();
  const [fechado, setFechado] = useState(false);
  const [chatAberto, setChatAberto] = useState(false);
  useEffect(() => { void carregar(); }, [carregar]);

  if (erro) return <p className="aviso m-8" role="alert">Não foi possível identificar quem acessa: {erro}</p>;
  if (!eu) return <p className="carregando m-8">Carregando…</p>;
  return (
    <div className="min-h-screen bg-papel font-texto text-tinta">
      <Rail papel={eu.papel} fechado={fechado} aoAlternar={() => setFechado((f) => !f)} />
      <div className={`flex min-h-screen flex-col transition-[margin] duration-200 ${fechado ? "ml-trilho-fechado" : "ml-trilho"}`}>
        <Topbar eu={eu} />
        <FaixaSaude ativo={eu.papel === "mantenedor"} />
        <BarraPendencias ativo={eu.papel === "mantenedor"} />
        <main className="flex-1 px-8 pb-12">
          <Outlet />
        </main>
      </div>
      {chatAberto
        ? <PainelChat papel={eu.papel} aoFechar={() => setChatAberto(false)} />
        : (
          <button className="btn-aprovar fixed bottom-6 right-6 z-20 flex items-center gap-2 shadow-lg" onClick={() => setChatAberto(true)} aria-label="Abrir o chat copiloto">
            <MessageCircle size={18} aria-hidden="true" /> Copiloto
          </button>
        )}
    </div>
  );
}
