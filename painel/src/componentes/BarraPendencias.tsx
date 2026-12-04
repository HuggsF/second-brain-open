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
    <nav aria-label="Pendências" className="flex flex-wrap items-center gap-2 border-b border-linha bg-carimbo-claro px-8 py-1.5 text-xs">
      <strong>{itens.length} pendência(s):</strong>
      {itens.slice(0, 5).map((p) => (
        <Link key={`${p.tipo}-${p.id}`} to={p.link} className="rounded border border-carimbo bg-folha px-2 py-0.5 text-carimbo hover:underline">
          {TIPO[p.tipo] ?? p.tipo}: {p.titulo}
        </Link>
      ))}
      {itens.length > 5 && <span>e mais {itens.length - 5}</span>}
    </nav>
  );
}
