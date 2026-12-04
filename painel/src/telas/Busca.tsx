import { useMemo, useState, type FormEvent } from "react";
import { Link } from "react-router";
import { api } from "../api/cliente.ts";
import { destinoDaFonte } from "../busca.ts";
import { DuasColunas, Leitor, Titulo } from "./comum.tsx";

interface Fonte { caminho: string; titulo: string; trecho: string }
interface Resultado { pergunta: string; fontes: Fonte[] }

function Destacado({ texto, termos }: { texto: string; termos: string[] }) {
  if (!termos.length) return <>{texto}</>;
  const re = new RegExp(`(${termos.map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|")})`, "gi");
  return <>{texto.split(re).map((parte, i) => (i % 2 === 1 ? <mark key={i}>{parte}</mark> : parte))}</>;
}

export function Busca() {
  const [pergunta, setPergunta] = useState("");
  const [resultado, setResultado] = useState<Resultado | null>(null);
  const [aberta, setAberta] = useState("");
  const [erro, setErro] = useState("");
  const termos = useMemo(() => (resultado?.pergunta || "").split(/\s+/).filter((t) => t.length > 2), [resultado]);

  async function buscar(e: FormEvent) {
    e.preventDefault();
    if (!pergunta.trim()) return;
    setErro("");
    try {
      setResultado(await api.busca(pergunta.trim()));
      setAberta("");
    } catch (err) {
      setErro((err as Error).message);
    }
  }

  return (
    <section>
      <Titulo>Buscar</Titulo>
      <form onSubmit={buscar} role="search" className="mb-6 flex max-w-2xl gap-2">
        <label htmlFor="pergunta" className="sr-only">Pergunta</label>
        <input id="pergunta" className="campo" value={pergunta} onChange={(e) => setPergunta(e.target.value)}
          placeholder="O que eu decidi sobre…" autoComplete="off" />
        <button type="submit" className="btn-aprovar">Buscar</button>
      </form>
      {erro && <p className="aviso">{erro}</p>}
      {resultado && resultado.fontes.length === 0 && <p className="text-grafite">Nenhuma nota responde a isso. Tente outras palavras.</p>}
      {resultado && resultado.fontes.length > 0 && (
        <DuasColunas
          lista={
            <ul className="space-y-1">
              {resultado.fontes.map((f) => {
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
                    {destino.tipo === "nota" && (
                      <button className={`item ${f.caminho === aberta ? "item-ativo" : ""}`} onClick={() => setAberta(f.caminho)}>{conteudo}</button>
                    )}
                    {destino.tipo === "projeto" && <Link className="item" to={`/projetos/${encodeURIComponent(destino.slug)}`}>{conteudo}</Link>}
                    {destino.tipo === "nenhum" && <div className="item">{conteudo}</div>}
                  </li>
                );
              })}
            </ul>
          }
          mesa={aberta ? <Leitor caminho={aberta} /> : <p className="text-grafite">Escolha uma fonte para ler a nota inteira.</p>}
        />
      )}
    </section>
  );
}
