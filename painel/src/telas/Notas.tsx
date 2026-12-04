import { useEffect, useMemo, useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router";
import { api } from "../api/cliente.ts";
import { destinoDaFonte } from "../busca.ts";
import { DuasColunas, Leitor, Titulo } from "./comum.tsx";

interface Recente { caminho: string; titulo: string; tipo?: string; data?: string }
interface Fonte { caminho: string; titulo: string; trecho: string }

function Destacado({ texto, termos }: { texto: string; termos: string[] }) {
  if (!termos.length) return <>{texto}</>;
  const re = new RegExp(`(${termos.map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|")})`, "gi");
  return <>{texto.split(re).map((parte, i) => (i % 2 === 1 ? <mark key={i}>{parte}</mark> : parte))}</>;
}

// Notas recentes do vault e busca textual na mesma tela: sem busca, a lista é a das recentes.
export function Notas() {
  const [recentes, setRecentes] = useState<Recente[] | null>(null);
  const [pergunta, setPergunta] = useState("");
  const [busca, setBusca] = useState<{ pergunta: string; fontes: Fonte[] } | null>(null);
  const [aberta, setAberta] = useState("");
  const [erro, setErro] = useState("");
  const pedida = useSearchParams()[0].get("caminho") || ""; // vem do chat
  const termos = useMemo(() => (busca?.pergunta || "").split(/\s+/).filter((t) => t.length > 2), [busca]);
  useEffect(() => {
    api.recentes()
      .then((d: { notas: Recente[] }) => { setRecentes(d.notas); setAberta((a) => a || d.notas[0]?.caminho || ""); })
      .catch((e: Error) => setErro(e.message));
  }, []);
  useEffect(() => { if (pedida) setAberta(pedida); }, [pedida]); // segue o parâmetro mesmo já estando em Notas

  async function buscar(e: FormEvent) {
    e.preventDefault();
    if (!pergunta.trim()) { setBusca(null); return; }
    setErro("");
    try {
      setBusca(await api.busca(pergunta.trim()));
    } catch (err) {
      setErro((err as Error).message);
    }
  }

  const formulario = (
    <form onSubmit={buscar} role="search" className="mb-6 flex max-w-2xl gap-2">
      <label htmlFor="pergunta" className="sr-only">Buscar nas notas</label>
      <input id="pergunta" className="campo" type="search" value={pergunta} placeholder="O que eu decidi sobre…" autoComplete="off"
        onChange={(e) => { setPergunta(e.target.value); if (!e.target.value) setBusca(null); }} />
      <button type="submit" className="btn-aprovar">Buscar</button>
    </form>
  );

  let lista;
  if (busca) {
    lista = busca.fontes.length === 0
      ? <p className="text-grafite">Nenhuma nota responde a isso. Tente outras palavras.</p>
      : (
        <ul aria-label="Resultados da busca" className="space-y-1">
          {busca.fontes.map((f) => {
            const destino = destinoDaFonte(f.caminho);
            const conteudo = (
              <>
                <span className="block font-semibold">{f.titulo || f.caminho}</span>
                <span className="block text-sm text-grafite"><Destacado texto={f.trecho} termos={termos} /></span>
                {destino.tipo === "projeto" && <span className="meta">página de projeto: abrir o projeto</span>}
              </>
            );
            return (
              <li key={f.caminho}>
                {destino.tipo === "nota" && <button className={`item ${f.caminho === aberta ? "item-ativo" : ""}`} onClick={() => setAberta(f.caminho)}>{conteudo}</button>}
                {destino.tipo === "projeto" && <Link className="item" to={`/projetos/${encodeURIComponent(destino.slug)}`}>{conteudo}</Link>}
                {destino.tipo === "nenhum" && <div className="item">{conteudo}</div>}
              </li>
            );
          })}
        </ul>
      );
  } else if (recentes === null) lista = <p className="carregando">Lendo o vault…</p>;
  else if (recentes.length === 0) lista = <p className="text-grafite">O vault está vazio.</p>;
  else lista = (
    <ul aria-label="Notas recentes" className="space-y-1">
      {recentes.map((n) => (
        <li key={n.caminho}>
          <button className={`item ${n.caminho === aberta ? "item-ativo" : ""}`} onClick={() => setAberta(n.caminho)}>
            <span className="block font-semibold">{n.titulo}</span>
            <span className="meta">{n.tipo || "nota"}{n.data ? `, ${n.data}` : ""}</span>
          </button>
        </li>
      ))}
    </ul>
  );

  return (
    <section>
      <Titulo>Notas</Titulo>
      {formulario}
      {erro && <p className="aviso mb-4">{erro}</p>}
      <DuasColunas lista={lista} mesa={aberta ? <Leitor caminho={aberta} /> : <p className="text-grafite">Escolha uma nota para ler.</p>} />
    </section>
  );
}
