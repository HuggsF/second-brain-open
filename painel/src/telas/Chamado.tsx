import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Link, useParams } from "react-router";
import { api, type ErroDaApi } from "../api/cliente.ts";
import type { ChamadoDetalhe } from "../api/tipos.ts";
import { Galeria } from "../componentes/artefatos/Galeria.tsx";
import { transicoesDoChamado } from "../envio.ts";
import { NOMES_ESTADO, NOMES_EVENTO } from "./chamado-comum.ts";
import { dataCurta } from "./comum.tsx";

export function Chamado() {
  const { id = "" } = useParams();
  const [ch, setCh] = useState<ChamadoDetalhe | null>(null);
  const [naoAchou, setNaoAchou] = useState(false);
  const [erro, setErro] = useState("");
  const [acaoErro, setAcaoErro] = useState("");
  const [texto, setTexto] = useState("");
  const [ocupado, setOcupado] = useState(false);

  const carregar = useCallback(() =>
    api.chamado(id).then((r) => { setCh(r); setNaoAchou(false); }).catch((e: ErroDaApi) => (e.status === 404 ? setNaoAchou(true) : setErro(e.message))), [id]);
  useEffect(() => { setCh(null); setNaoAchou(false); setErro(""); void carregar(); }, [carregar]);

  async function agir(fazer: () => Promise<unknown>) {
    setAcaoErro("");
    setOcupado(true);
    try { await fazer(); await carregar(); } catch (e) { setAcaoErro((e as Error).message); }
    setOcupado(false);
  }

  const comentar = (e: FormEvent) => {
    e.preventDefault();
    void agir(async () => { await api.comentar(id, texto.trim()); setTexto(""); });
  };

  const voltar = <Link to="/chamados" className="text-sm text-carimbo underline">← Chamados</Link>;
  if (naoAchou) return <section>{voltar}<p className="aviso mt-3" role="alert">Chamado não encontrado.</p></section>;
  if (erro) return <section>{voltar}<p className="aviso mt-3" role="alert">{erro}</p></section>;
  if (!ch) return <section>{voltar}<p className="carregando mt-3">Abrindo o chamado…</p></section>;

  return (
    <section>
      {voltar}
      <h1 className="mt-2 font-titulo text-2xl font-extrabold tracking-tight">{ch.id} · {ch.titulo}</h1>
      <p className="meta mb-4">
        {ch.fornecedor} · {NOMES_ESTADO[ch.estado] ?? ch.estado}
        {ch.projeto && <> · projeto {ch.projeto}</>}
        {ch.demanda && <> · demanda <Link className="text-carimbo underline" to={`/demandas/${encodeURIComponent(ch.demanda)}`}>{ch.demanda}</Link></>}
      </p>

      <div className="mb-4 flex flex-wrap items-center gap-2">
        {transicoesDoChamado(ch.estado).map((e) => (
          <button key={e} className="btn" disabled={ocupado} onClick={() => void agir(() => api.estadoChamado(id, e))}>
            Marcar como {NOMES_ESTADO[e].toLowerCase()}
          </button>
        ))}
        {!ch.demanda && (
          <button className="btn-aprovar" disabled={ocupado} onClick={() => void agir(() => api.ingerir(id))}>Ingerir como demanda</button>
        )}
      </div>
      {acaoErro && <p className="aviso mb-4" role="alert">{acaoErro}</p>}

      <h2 className="mb-2 text-sm font-semibold">Histórico</h2>
      <ol className="mb-4 grid gap-2">
        {ch.eventos.map((ev, i) => (
          <li key={i} className="cartao text-sm">
            <span className="meta">{NOMES_EVENTO[ev.tipo] ?? ev.tipo} · {ev.quem} · {dataCurta(ev.quando)}</span>
            <p className="whitespace-pre-wrap">{ev.texto}</p>
          </li>
        ))}
      </ol>

      <form onSubmit={comentar} className="mb-4 grid gap-2" aria-label="Novo comentário">
        <label className="text-sm font-semibold" htmlFor="comentario">Comentar</label>
        <textarea id="comentario" className="campo" rows={3} maxLength={2000} value={texto} onChange={(e) => setTexto(e.target.value)} />
        <button className="btn self-start" disabled={ocupado || !texto.trim()}>Enviar comentário</button>
      </form>

      <Galeria tipo="chamado" alvo={ch.id} aoMudar={() => void carregar()} />
    </section>
  );
}
