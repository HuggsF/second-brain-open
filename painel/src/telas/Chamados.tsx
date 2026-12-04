import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router";
import { api, type ErroDaApi } from "../api/cliente.ts";
import type { Chamado } from "../api/tipos.ts";
import { NOMES_ESTADO } from "./chamado-comum.ts";
import { Titulo } from "./comum.tsx";

export function Chamados() {
  const ir = useNavigate();
  const [lista, setLista] = useState<Chamado[] | null>(null);
  const [fornecedores, setFornecedores] = useState<string[]>([]);
  const [fornecedor, setFornecedor] = useState("manual");
  const [titulo, setTitulo] = useState("");
  const [projeto, setProjeto] = useState("");
  const [erro, setErro] = useState("");
  const [enviando, setEnviando] = useState(false);

  const carregar = useCallback(() => api.chamados().then((r) => setLista(r.chamados)).catch((e: Error) => setErro(e.message)), []);
  useEffect(() => {
    void carregar();
    api.fornecedores().then((r) => { setFornecedores(r.fornecedores); setFornecedor(r.fornecedores[0] ?? "manual"); }).catch(() => {});
  }, [carregar]);

  async function criar(e: FormEvent) {
    e.preventDefault();
    setErro("");
    setEnviando(true);
    try {
      const novo = await api.criarChamado(titulo.trim(), projeto.trim());
      ir(`/chamados/${encodeURIComponent(novo.id)}`);
    } catch (x) {
      setErro((x as ErroDaApi).message);
      setEnviando(false);
    }
  }

  return (
    <section>
      <Titulo>Chamados</Titulo>
      <form onSubmit={criar} className="cartao mb-6 grid gap-3 sm:grid-cols-[1fr_12rem_9rem_auto] sm:items-end" aria-label="Novo chamado">
        <label className="text-sm font-semibold">Título
          <input className="campo mt-1 font-normal" value={titulo} onChange={(e) => setTitulo(e.target.value)} required maxLength={200} />
        </label>
        <label className="text-sm font-semibold">Projeto (opcional)
          <input className="campo mt-1 font-normal" value={projeto} onChange={(e) => setProjeto(e.target.value)} />
        </label>
        <label className="text-sm font-semibold">Fornecedor
          <select className="campo mt-1 font-normal" value={fornecedor} onChange={(e) => setFornecedor(e.target.value)}>
            {(fornecedores.length ? fornecedores : ["manual"]).map((f) => <option key={f}>{f}</option>)}
          </select>
        </label>
        <button className="btn-aprovar" disabled={enviando || !titulo.trim()}>Abrir chamado</button>
      </form>
      {erro && <p className="aviso mb-4" role="alert">{erro}</p>}
      {!lista && !erro && <p className="carregando">Carregando chamados…</p>}
      {lista?.length === 0 && <p className="meta">Nenhum chamado.</p>}
      {lista && lista.length > 0 && (
        <ul className="grid gap-2">
          {lista.map((c) => (
            <li key={c.id}>
              <Link to={`/chamados/${encodeURIComponent(c.id)}`} className="cartao flex items-center gap-3 text-sm hover:bg-papel">
                <span className="font-mono font-semibold">{c.id}</span>
                <span className="min-w-0 flex-1 truncate">{c.titulo}</span>
                <span className="meta">{c.fornecedor}</span>
                <span className="rounded-full border border-linha px-2 py-0.5 text-xs font-semibold">{NOMES_ESTADO[c.estado] ?? c.estado}</span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
