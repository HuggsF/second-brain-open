import { useEffect, useState } from "react";
import { Link } from "react-router";
import { api } from "../api/cliente.ts";
import { barraDeFases } from "../quadro.ts";
import { Titulo } from "./comum.tsx";
import { Situacao } from "./projeto-comum.tsx";

const COR_FASE: Record<string, string> = {
  intake: "bg-slate-300", spike: "bg-sky-300", spec: "bg-indigo-300", dev: "bg-carimbo", review: "bg-amber-400",
  done: "bg-green-500", blocked: "bg-alerta", cancelled: "bg-grafite",
};

function Barra({ fases }: { fases: Record<string, number> }) {
  const { total, segmentos } = barraDeFases(fases);
  if (!total) return <span className="meta">sem demandas</span>;
  const resumo = segmentos.map((s) => `${s.quantidade} em ${s.nome}`).join(", ");
  return (
    <span className="mt-2 flex h-2 w-full overflow-hidden rounded-full bg-papel" role="img" aria-label={resumo} title={resumo}>
      {segmentos.map((s) => <span key={s.fase} className={COR_FASE[s.fase]} style={{ flexGrow: s.quantidade }} />)}
    </span>
  );
}

export function Projetos() {
  const [lista, setLista] = useState<any[] | null>(null);
  const [erro, setErro] = useState("");
  useEffect(() => {
    api.projetos().then((r: { projetos: any[] }) => setLista(r.projetos)).catch((e: Error) => setErro(e.message));
  }, []);

  let corpo;
  if (erro) corpo = <p className="aviso">{erro}</p>;
  else if (lista === null) corpo = <p className="carregando">Lendo as fichas…</p>;
  else if (lista.length === 0) {
    corpo = (
      <div className="cartao max-w-xl">
        <h2 className="font-titulo text-xl font-bold">Nenhuma ficha ainda.</h2>
        <p className="mt-2 text-grafite">Crie uma com <code>cli.py ficha nova</code> e ela aparece aqui com o quadro das demandas.</p>
      </div>
    );
  } else corpo = (
    <ul className="grid gap-4 md:grid-cols-2 xl:grid-cols-3" aria-label="Fichas">
      {lista.map((p) => (
        <li key={p.slug}>
          <Link to={`/projetos/${encodeURIComponent(p.slug)}`} className="cartao block hover:border-carimbo">
            <span className="block font-titulo text-lg font-bold">{p.nome}</span>
            <span className="meta mt-1 flex items-center gap-2">
              <Situacao valor={p.situacao} />
              {p.problemas > 0 && <span>{p.problemas} problemas</span>}
            </span>
            <Barra fases={p.fases} />
          </Link>
        </li>
      ))}
    </ul>
  );
  return <section><Titulo>Projetos</Titulo>{corpo}</section>;
}
