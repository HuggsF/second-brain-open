import { useEffect, useState } from "react";
import { api } from "./api/cliente.ts";
import { NOMES_ESTADO, resumoDaVolta } from "./execucoes.ts";

// Aba Execuções: o que o agente está fazendo, onde parou e o ok que espera.
export function Execucoes() {
  const [lista, setLista] = useState(null);
  const [erro, setErro] = useState("");
  const [aberta, setAberta] = useState(null);
  const [ocupado, setOcupado] = useState(false);

  const carregar = () => api.execucoes().then((d) => setLista(d.execucoes)).catch((e) => setErro(e.message));
  useEffect(() => {
    carregar();
  }, []);

  async function responder(id, resposta, passo) {
    setOcupado(true);
    setErro("");
    try {
      await api.responderExecucao(id, resposta, passo);
      await carregar();
    } catch (e) {
      setErro(e.message);
    } finally {
      setOcupado(false);
    }
  }

  if (erro && !lista) return <p className="aviso" role="alert">{erro}</p>;
  if (!lista) return <p className="carregando">Carregando…</p>;
  if (!lista.length) return <p className="vazio">Nenhuma execução ainda.</p>;
  return (
    <section className="lista-execucoes">
      {erro && <p className="aviso" role="alert">{erro}</p>}
      {lista.map((ex) => (
        <article key={ex.id} className={`cartao execucao ${ex.estado}`}>
          <button className="item" onClick={() => setAberta(aberta === ex.id ? null : ex.id)} aria-expanded={aberta === ex.id}>
            <span className="item-meta">#{ex.id} · {ex.demanda || ex.tipo} · {NOMES_ESTADO[ex.estado] || ex.estado}</span>
            <strong>{ex.objetivo || ex.tipo}</strong>
          </button>
          {ex.motivo && <p className="dica">{ex.motivo}</p>}
          {ex.parado && ex.historico.length > 0 && !("observacao" in ex.historico[ex.historico.length - 1]) && (
            <pre className="pendente">{ex.historico[ex.historico.length - 1].argumentos}</pre>
          )}
          {ex.estado === "aguardando_aprovacao" && (
            <div className="acoes">
              <button className="aprovar" disabled={ocupado} onClick={() => responder(ex.id, "aprovada", ex.parado)}>Aprovar</button>
              <button className="recusar" disabled={ocupado} onClick={() => responder(ex.id, "recusada", ex.parado)}>Recusar</button>
            </div>
          )}
          {aberta === ex.id && (
            <ol className="voltas">
              {ex.historico.map((h) => <li key={h.volta}>{resumoDaVolta(h)}</li>)}
            </ol>
          )}
        </article>
      ))}
    </section>
  );
}
