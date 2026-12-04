import { useEffect, useState } from "react";
import { Outlet } from "react-router";
import { Rail } from "./Rail.tsx";
import { Topbar } from "./Topbar.tsx";
import { FaixaSaude } from "../componentes/FaixaSaude.tsx";
import { BarraPendencias } from "../componentes/BarraPendencias.tsx";
import { MessageSquare } from "lucide-react";
import { PainelChat } from "../componentes/chat/PainelChat.tsx";
import { useEu } from "../stores/eu.ts";

// Fundo vivo (aurora e grade de pontos) atrás de trilho e topo transparentes; o copiloto abre à direita.
export function AppShell() {
  const { eu, erro, carregar } = useEu();
  const [fechado, setFechado] = useState(false);
  const [chatAberto, setChatAberto] = useState(false);
  useEffect(() => { void carregar(); }, [carregar]);

  if (erro) return <p className="aviso m-8" role="alert">Não foi possível identificar quem acessa: {erro}</p>;
  if (!eu) return <p className="carregando m-8">Carregando…</p>;
  return (
    <div className="fundo-shell min-h-screen font-texto text-tinta">
      <div className="aurora" aria-hidden="true"><span className="rosa" /><span className="ciano" /><span className="verde" /></div>
      <div className="grade-pontos" aria-hidden="true" />
      <Rail papel={eu.papel} fechado={fechado} aoAlternar={() => setFechado((f) => !f)} />
      <div className={`relative z-10 flex min-h-screen flex-col transition-[margin] duration-300 ${fechado ? "ml-trilho-fechado" : "ml-trilho"} ${chatAberto ? "lg:mr-[26rem]" : ""}`}>
        <Topbar eu={eu} />
        <FaixaSaude ativo={eu.papel === "mantenedor"} />
        <BarraPendencias ativo={eu.papel === "mantenedor"} />
        <main className="surge flex-1 px-8 pb-12 pt-2">
          <Outlet />
        </main>
      </div>
      {chatAberto
        ? <PainelChat papel={eu.papel} aoFechar={() => setChatAberto(false)} />
        : (
          <button
            className="fixed bottom-5 right-5 z-30 grid size-12 place-items-center rounded-full bg-tinta text-fundo shadow-lg transition-transform hover:scale-105"
            onClick={() => setChatAberto(true)} aria-label="Abrir o chat copiloto" title="Copiloto"
          >
            <MessageSquare size={20} aria-hidden="true" />
          </button>
        )}
    </div>
  );
}
