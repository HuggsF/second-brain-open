import { useEffect, useState } from "react";
import { Link } from "react-router";
import { api } from "../api/cliente.ts";
import { contadoresDoInicio, fontesDoInicio, type DadosDoInicio } from "../inicio.ts";
import { useEu } from "../stores/eu.ts";
import { Titulo, dataCurta } from "./comum.tsx";
import { useInclinacao } from "../componentes/useInclinacao.ts";

interface Pendencia { tipo: string; id: string; titulo: string; desde: string; link: string }

function Contador({ valor, rotulo, link }: { valor: number | string; rotulo: string; link: string }) {
  const inclina = useInclinacao<HTMLAnchorElement>(5);
  return (
    <Link {...inclina} to={link} className="vidro vidro-vivo inclina group relative block overflow-hidden rounded-2xl p-5">
      <span className="reflexo" aria-hidden="true" />
      <span className="ponto ponto-vivo absolute right-4 top-4" aria-hidden="true" />
      <span className="block font-titulo text-4xl font-extrabold tabular-nums">{valor}</span>
      <span className="meta">{rotulo}</span>
    </Link>
  );
}

export function Inicio() {
  const papel = useEu((s) => s.eu!.papel);
  const [dados, setDados] = useState<(DadosDoInicio & { pendencias: Pendencia[] }) | null>(null);
  const [erro, setErro] = useState("");
  useEffect(() => {
    // a colaboradora não chama /api/estado: é rota do mantenedor e devolveria 403
    const fontes = fontesDoInicio(papel);
    Promise.all([
      fontes.includes("estado") ? api.estado() : Promise.resolve(undefined),
      api.pendencias(),
      api.projetos(),
    ])
      .then(([estado, p, pr]) => setDados({ estado, pendencias: p.pendencias, projetos: pr.projetos }))
      .catch((e: Error) => setErro(e.message));
  }, [papel]);

  if (erro) return <p className="aviso">{erro}</p>;
  if (!dados) return <p className="carregando">Conectando…</p>;
  return (
    <section>
      <Titulo>Início</Titulo>
      <ul className="mb-8 grid gap-4 sm:grid-cols-2 xl:grid-cols-4" aria-label="Resumo">
        {contadoresDoInicio(papel, dados).map((c) => (
          <li key={c.chave}><Contador valor={c.valor} rotulo={c.rotulo} link={c.link} /></li>
        ))}
      </ul>
      <h2 className="rotulo-secao mb-3">Esperando você</h2>
      {dados.pendencias.length === 0 ? (
        <p className="text-grafite">Nada esperando.</p>
      ) : (
        <ul className="vidro-coluna max-w-2xl space-y-1 rounded-2xl p-2">
          {dados.pendencias.map((p: Pendencia) => (
            <li key={`${p.tipo}-${p.id}`}>
              <Link to={p.link} className="item">
                <span className="block font-semibold">{p.titulo}</span>
                <span className="meta">{p.tipo}, {dataCurta(p.desde)}</span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
