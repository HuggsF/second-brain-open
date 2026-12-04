import { useEffect, useState } from "react";
import { api } from "../api/cliente.ts";
import { NOMES_ESTADO, resumoDaVolta } from "../execucoes.ts";
import { Titulo } from "./comum.tsx";

// O que o agente está fazendo, onde parou e o ok que espera.
export function Execucoes() {
  const [lista, setLista] = useState<any[] | null>(null);
  const [erro, setErro] = useState("");
  const [aberta, setAberta] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);

  const carregar = () => api.execucoes().then((d: { execucoes: any[] }) => setLista(d.execucoes)).catch((e: Error) => setErro(e.message));
  useEffect(() => { void carregar(); }, []);

  async function responder(id: string, resposta: string, passo?: string) {
    setOcupado(true);
    setErro("");
    try {
      await api.responderExecucao(id, resposta, passo);
      await carregar();
    } catch (e) {
      setErro((e as Error).message);
    } finally {
      setOcupado(false);
    }
  }

  let corpo;
  if (erro && !lista) corpo = <p className="aviso" role="alert">{erro}</p>;
  else if (!lista) corpo = <p className="carregando">Carregando…</p>;
  else if (!lista.length) corpo = <p className="text-grafite">Nenhuma execução ainda.</p>;
  else corpo = (
    <div className="max-w-3xl space-y-4">
      {erro && <p className="aviso" role="alert">{erro}</p>}
      {lista.map((ex) => (
        <article key={ex.id} className="cartao">
          <button className="item" onClick={() => setAberta(aberta === ex.id ? null : ex.id)} aria-expanded={aberta === ex.id}>
            <span className="meta block">#{ex.id} · {ex.demanda || ex.tipo} · {NOMES_ESTADO[ex.estado] || ex.estado}</span>
            <strong>{ex.objetivo || ex.tipo}</strong>
          </button>
          {ex.motivo && <p className="mt-2 text-sm text-grafite">{ex.motivo}</p>}
          {ex.parado && ex.historico.length > 0 && !("observacao" in ex.historico[ex.historico.length - 1]) && (
            <pre className="mt-2 overflow-x-auto rounded-lg bg-papel p-3 text-xs">{ex.historico[ex.historico.length - 1].argumentos}</pre>
          )}
          {ex.estado === "aguardando_aprovacao" && (
            <div className="mt-3 flex gap-2">
              <button className="btn-aprovar" disabled={ocupado} onClick={() => responder(ex.id, "aprovada", ex.parado)}>Aprovar</button>
              <button className="btn-recusar" disabled={ocupado} onClick={() => responder(ex.id, "recusada", ex.parado)}>Recusar</button>
            </div>
          )}
          {aberta === ex.id && (
            <ol className="mt-3 list-decimal space-y-1 pl-6 text-sm">
              {ex.historico.map((h: any) => <li key={h.volta}>{resumoDaVolta(h)}</li>)}
            </ol>
          )}
        </article>
      ))}
    </div>
  );
  return <section><Titulo>Execuções</Titulo>{corpo}</section>;
}
