import { useEffect, useState } from "react";
import { api } from "../api/cliente.ts";
import type { Atuando as Dados } from "../api/tipos.ts";
import { Link } from "react-router";
import { Titulo, dataCurta } from "./comum.tsx";

// Quem está com execução na mão e quais demandas esperam.
export function Atuando() {
  const [d, setD] = useState<Dados | null>(null);
  const [erro, setErro] = useState("");
  useEffect(() => { api.atuando().then(setD).catch((e: Error) => setErro(e.message)); }, []);
  if (erro) return <p className="aviso" role="alert">{erro}</p>;
  if (!d) return <p className="carregando">Carregando…</p>;
  return (
    <section className="max-w-3xl space-y-6">
      <Titulo>Atuando</Titulo>
      <div>
        <h2 className="mb-2 font-titulo text-xl font-bold">Agentes com execução ativa</h2>
        {!d.donos.length ? <p className="text-grafite">Ninguém atuando agora.</p> : (
          <ul className="space-y-2">
            {d.donos.map((x) => (
              <li key={x.dono} className="cartao"><strong>{x.dono}</strong>
                <span className="meta block">{x.execucoes_ativas} execução(ões) ativa(s) · última {dataCurta(x.ultima)}</span></li>
            ))}
          </ul>
        )}
      </div>
      <div>
        <h2 className="mb-2 font-titulo text-xl font-bold">Demandas esperando</h2>
        {!d.esperando.length ? <p className="text-grafite">Nenhuma demanda esperando.</p> : (
          <ul className="space-y-2">
            {d.esperando.map((x) => (
              <li key={x.demanda} className="cartao">
                <Link to={`/demandas/${encodeURIComponent(x.demanda)}`} className="font-semibold text-carimbo underline">{x.demanda}</Link>
                <span className="block text-sm">{x.motivo}</span>
                {x.desde && <span className="meta">desde {dataCurta(x.desde)}</span>}
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}
