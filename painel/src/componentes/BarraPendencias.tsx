import { Link } from "react-router";
import { api } from "../api/cliente.ts";
import { useSondagem } from "./useSondagem.ts";

const TIPO = { proposta: "Proposta", execucao: "Execução", aprovacao: "Aprovação" } as const;

// O backend devolve lista vazia à colaboradora; por isso só o mantenedor consulta (a cada 30 s).
export function BarraPendencias({ ativo }: { ativo: boolean }) {
  const r = useSondagem(api.pendencias, 30_000, ativo);
  const itens = r?.pendencias ?? [];
  if (!ativo || !itens.length) return null;
  return (
    <nav aria-label="Pendências" className="mx-8 mb-2 flex flex-wrap items-center gap-2 rounded-2xl border border-carimbo/20 bg-carimbo/[0.07] px-4 py-1.5 text-xs">
      <strong>{itens.length} pendência(s):</strong>
      {itens.slice(0, 5).map((p) => (
        <Link key={`${p.tipo}-${p.id}`} to={p.link} className="rounded-full border border-carimbo/30 bg-carimbo/10 px-2.5 py-0.5 text-blue-200 transition-colors hover:bg-carimbo/20">
          {TIPO[p.tipo] ?? p.tipo}: {p.titulo}
        </Link>
      ))}
      {itens.length > 5 && <span>e mais {itens.length - 5}</span>}
    </nav>
  );
}
