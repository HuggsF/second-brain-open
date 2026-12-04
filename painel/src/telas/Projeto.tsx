import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { Link, useParams } from "react-router";
import { api } from "../api/cliente.ts";
import type { ErroDaApi } from "../api/cliente.ts";
import { NOMES_FASE, TRILHAS, itensDoPasso, montarQuadro, rotuloDias, textoDaRecusa } from "../quadro.ts";
import { Markdown } from "./comum.tsx";
import { Situacao } from "./projeto-comum.tsx";

const SELO: Record<string, string> = { green: "em dia", yellow: "parada há alguns dias", red: "parada há muito tempo" };
const COR_SELO: Record<string, string> = { green: "bg-green-500", yellow: "bg-amber-400", red: "bg-alerta" };
const ACOES: Record<string, { rotulo: string; carimbo: string }> = {
  bloquear: { rotulo: "Bloquear", carimbo: "Bloqueada" },
  desbloquear: { rotulo: "Desbloquear", carimbo: "Desbloqueada" },
  cancelar: { rotulo: "Cancelar demanda", carimbo: "Cancelada" },
};
const SITUACAO_SECAO: Record<string, string> = { ok: "ok", nao_se_aplica: "não se aplica", problema: "problema" };

const Dobra = ({ resumo, children, aberto }: { resumo: ReactNode; children: ReactNode; aberto?: boolean }) => (
  <details className="cartao" open={aberto}>
    <summary className="flex cursor-pointer items-center justify-between gap-3 font-semibold">{resumo}</summary>
    <div className="mt-3">{children}</div>
  </details>
);

function Cartao({ cartao, aberto, movido, aoAbrir }: { cartao: any; aberto: boolean; movido: boolean; aoAbrir: (id: string) => void }) {
  return (
    <li>
      <button
        className={`block w-full rounded-lg border bg-folha p-3 text-left transition-colors ${aberto ? "border-carimbo" : "border-linha"} ${movido ? "bg-carimbo-claro" : ""}`}
        onClick={() => aoAbrir(cartao.id)} aria-expanded={aberto}
      >
        <span className="meta block font-mono">{cartao.id}</span>
        <span className="block text-sm font-semibold">{cartao.titulo}</span>
        <span className="meta mt-1 flex items-center gap-2">
          <span className={`size-2.5 rounded-full ${COR_SELO[cartao.selo] || "bg-grafite"}`} role="img" aria-label={SELO[cartao.selo]} title={SELO[cartao.selo]} />
          {rotuloDias(cartao.dias)}
        </span>
        {cartao.aguardando && <span className="meta block">aguardando: {cartao.aguardando}</span>}
      </button>
    </li>
  );
}

function Coluna({ coluna, aberta, movida, aoAbrir }: { coluna: any; aberta: string; movida: string; aoAbrir: (id: string) => void }) {
  return (
    <section className="min-w-48 rounded-xl bg-papel p-2" aria-label={`${coluna.nome}, ${coluna.cartoes.length}`}>
      <h3 className="mb-2 flex justify-between px-1 text-sm font-bold">{coluna.nome} <span className="meta">{coluna.cartoes.length}</span></h3>
      <ul className="space-y-2">
        {coluna.cartoes.map((c: any) => <Cartao key={c.id} cartao={c} aberto={c.id === aberta} movido={c.id === movida} aoAbrir={aoAbrir} />)}
      </ul>
    </section>
  );
}

function Triagem({ triagem }: { triagem: any }) {
  const trilha = TRILHAS[triagem.trilha as keyof typeof TRILHAS];
  if (triagem.estado === "ausente") {
    return <p className="my-3 text-sm">Triagem: <strong>não feita.</strong> É ela que escolhe a trilha, e a trilha define o que cada passagem cobra.</p>;
  }
  return (
    <p className="my-3 text-sm">
      Triagem: <strong>{triagem.estado === "aprovada" ? `aprovada por ${triagem.aprovada_por}` : "esperando aprovação"}</strong>
      {trilha && <> · trilha <strong>{trilha.nome}</strong>: {trilha.explica}</>}
    </p>
  );
}

export function Caminho({ passos }: { passos: any[] }) {
  return (
    <ol className="my-3 space-y-2" aria-label="Caminho da demanda">
      {passos.map((p) => {
        const { frase, itens } = itensDoPasso(p);
        return (
          <li key={p.de} className={`rounded-lg border border-linha p-3 text-sm ${p.estado === "adiante" ? "opacity-70" : ""}`}>
            <span className="font-semibold">
              <span aria-hidden="true">{p.estado === "passou" ? "✓" : p.estado === "atual" ? "●" : "○"} </span>
              {NOMES_FASE[p.de as keyof typeof NOMES_FASE]} → {NOMES_FASE[p.para as keyof typeof NOMES_FASE]}
              <span className="sr-only"> ({({ passou: "cumprida", atual: "próxima passagem", adiante: "mais adiante" } as Record<string, string>)[p.estado]})</span>
            </span>
            {frase && <span className="meta ml-2">{frase}</span>}
            {itens.length > 0 && (
              <ul className="mt-1 space-y-0.5">
                {itens.map((i) => (
                  <li key={i.texto} className={i.feito ? "text-grafite" : "text-alerta"}>
                    <span aria-hidden="true">{i.feito ? "✓" : "✗"}</span> {i.texto}
                    <span className="sr-only">{i.feito ? " (feito)" : " (falta)"}</span>
                  </li>
                ))}
              </ul>
            )}
          </li>
        );
      })}
    </ol>
  );
}

function DetalheDemanda({ id, aoMudar, aoFechar }: { id: string; aoMudar: (id: string) => void; aoFechar: () => void }) {
  const [d, setD] = useState<any>(null);
  const [motivo, setMotivo] = useState("");
  const [recusa, setRecusa] = useState<{ titulo: string; itens: string[] } | null>(null);
  const [carimbo, setCarimbo] = useState("");
  const [ocupado, setOcupado] = useState(false);
  const ref = useRef<HTMLElement>(null);

  useEffect(() => {
    setD(null);
    setRecusa(null);
    setMotivo("");
    api.demanda(id).then(setD).catch((e: ErroDaApi) => setRecusa(textoDaRecusa(e, "")));
  }, [id]);
  useEffect(() => { if (d) ref.current?.focus(); }, [d?.id]);

  async function executar(chamada: () => Promise<any>, destino: string, rotulo: string) {
    setOcupado(true);
    setRecusa(null);
    try {
      const nova = await chamada();
      setD(nova);
      setMotivo("");
      setCarimbo(rotulo);
      setTimeout(() => setCarimbo(""), 900);
      aoMudar(nova.id);
    } catch (e) {
      setRecusa(textoDaRecusa(e as ErroDaApi, destino));
    } finally {
      setOcupado(false);
    }
  }

  if (!d) return recusa ? <p className="aviso">{recusa.titulo}</p> : <p className="carregando">Abrindo a demanda…</p>;
  const semMotivo = !motivo.trim();
  return (
    <article className="cartao relative mt-4" aria-labelledby="titulo-demanda" tabIndex={-1} ref={ref}>
      {carimbo && <div className="absolute right-4 top-4 rounded-lg bg-carimbo px-4 py-2 font-titulo font-bold text-folha" role="status">{carimbo}</div>}
      <div className="flex items-start justify-between">
        <p className="meta font-mono">{d.id} · {NOMES_FASE[d.fase as keyof typeof NOMES_FASE]} · {rotuloDias(d.dias)}</p>
        <button className="btn" onClick={aoFechar} aria-label="Fechar a demanda">×</button>
      </div>
      <h3 id="titulo-demanda" className="font-titulo text-xl font-bold">{d.titulo}</h3>
      {d.descricao && <Markdown texto={d.descricao} />}
      <Triagem triagem={d.triagem} />
      <Caminho passos={d.caminho} />
      <label className="mb-3 block text-sm font-semibold">
        Motivo
        <input className="campo mt-1 font-normal" value={motivo} onChange={(e) => setMotivo(e.target.value)} placeholder="Por que esta mudança" />
      </label>
      <div className="flex flex-wrap gap-2">
        {d.destinos.map((f: string) => (
          <button key={f} className="btn-aprovar" disabled={ocupado}
            onClick={() => executar(() => api.mudarFase(d.id, f, motivo), f, `Em ${NOMES_FASE[f as keyof typeof NOMES_FASE]}`)}>
            Mover para {NOMES_FASE[f as keyof typeof NOMES_FASE]}
          </button>
        ))}
        {Object.entries(ACOES).filter(([a]) => d[`pode_${a}`]).map(([a, info]) => (
          <button key={a} className="btn-recusar" disabled={ocupado || semMotivo}
            title={semMotivo ? "Escreva o motivo primeiro" : undefined}
            onClick={() => executar(() => api.acao(d.id, a, motivo), a, info.carimbo)}>
            {info.rotulo}
          </button>
        ))}
      </div>
      {recusa && (
        <div className="aviso mt-3" role="alert">
          <p>{recusa.titulo}</p>
          {recusa.itens.length > 0 && <ul className="list-disc pl-6">{recusa.itens.map((i: string) => <li key={i}>{i}</li>)}</ul>}
        </div>
      )}
    </article>
  );
}

function Quadro({ slug }: { slug: string }) {
  const [fases, setFases] = useState<any>(null);
  const [aberta, setAberta] = useState("");
  const [movida, setMovida] = useState("");
  const [erro, setErro] = useState("");
  const carregar = useCallback(() => api.demandas(slug).then((r: { fases: any }) => setFases(r.fases)).catch((e: Error) => setErro(e.message)), [slug]);
  useEffect(() => { setFases(null); setAberta(""); void carregar(); }, [carregar]);

  if (erro) return <p className="aviso">{erro}</p>;
  if (fases === null) return <p className="carregando">Montando o quadro…</p>;
  const { colunas, faixa } = montarQuadro(fases);
  const naFaixa = faixa.reduce((s, c) => s + c.cartoes.length, 0);
  const mudou = (id: string) => {
    setMovida(id);
    setTimeout(() => setMovida(""), 400);
    void carregar();
  };
  const props = { aberta, movida, aoAbrir: (id: string) => setAberta((a) => (a === id ? "" : id)) };
  return (
    <>
      <div className="flex gap-3 overflow-x-auto pb-2">
        {colunas.map((c) => <Coluna key={c.fase} coluna={c} {...props} />)}
      </div>
      <details className="mt-3" open={naFaixa > 0 && faixa.some((c) => c.cartoes.some((x: any) => x.id === aberta))}>
        <summary className="cursor-pointer text-sm font-semibold">Bloqueadas e canceladas ({naFaixa})</summary>
        <div className="mt-2 flex gap-3 overflow-x-auto">
          {faixa.map((c) => <Coluna key={c.fase} coluna={c} {...props} />)}
        </div>
      </details>
      {aberta && <DetalheDemanda id={aberta} aoMudar={mudou} aoFechar={() => setAberta("")} />}
    </>
  );
}

function Ficha({ f }: { f: any }) {
  return (
    <div className="mt-6 space-y-3">
      <Dobra resumo="Resumo da ficha"><Markdown texto={f.resumo} /></Dobra>
      <Dobra resumo={`Seções (${f.secoes.length})`}>
        <ul className="space-y-2">
          {f.secoes.map((s: any) => (
            <li key={s.numero}>
              <details>
                <summary className="flex cursor-pointer items-center justify-between gap-3 text-sm">
                  <span>{s.arquivo}</span>
                  <span className={`text-xs font-semibold ${s.situacao === "problema" ? "text-alerta" : "text-grafite"}`}>{SITUACAO_SECAO[s.situacao]}</span>
                </summary>
                {s.problemas.length > 0 && <ul className="my-2 list-disc pl-6 text-sm text-alerta">{s.problemas.map((p: string) => <li key={p}>{p}</li>)}</ul>}
                {s.texto && <Markdown texto={s.texto} />}
              </details>
            </li>
          ))}
        </ul>
      </Dobra>
      <Dobra resumo={`Decisões (${f.adrs.length})`}>
        <ul className="space-y-2">
          {f.adrs.map((a: any) => (
            <li key={a.arquivo}>
              <details>
                <summary className="flex cursor-pointer justify-between gap-3 text-sm"><span>{a.id} · {a.titulo}</span><span className="meta">{a.status}</span></summary>
                <Markdown texto={a.texto} />
              </details>
            </li>
          ))}
        </ul>
      </Dobra>
      <Dobra resumo={`Auditorias (${f.auditorias.length})`}>
        <ul className="space-y-2">
          {f.auditorias.map((a: any) => (
            <li key={a.arquivo}>
              <details>
                <summary className="flex cursor-pointer items-center justify-between gap-3 text-sm"><span>{a.data} · {a.etapa} · {a.criterio}</span><Situacao valor={a.veredito} /></summary>
                {a.pendencia && <p className="my-2 text-sm text-alerta">Pendência: {a.pendencia}</p>}
                <Markdown texto={a.texto} />
              </details>
            </li>
          ))}
        </ul>
      </Dobra>
      {f.problemas.length > 0 && (
        <div className="aviso">
          <p>{f.problemas.length} {f.problemas.length === 1 ? "problema" : "problemas"} na ficha:</p>
          <ul className="list-disc pl-6">{f.problemas.map((p: string) => <li key={p}>{p}</li>)}</ul>
        </div>
      )}
    </div>
  );
}

export function Projeto() {
  const { slug = "" } = useParams();
  const [f, setF] = useState<any>(null);
  const [erro, setErro] = useState("");
  useEffect(() => {
    setF(null);
    setErro("");
    api.projeto(slug).then(setF).catch((e: Error) => setErro(e.message));
  }, [slug]);

  return (
    <section>
      <Link to="/projetos" className="text-sm text-carimbo underline">← Projetos</Link>
      {erro && <p className="aviso mt-4">{erro}</p>}
      {!erro && !f && <p className="carregando mt-4">Abrindo a ficha…</p>}
      {f && (
        <>
          <header className="my-4">
            <h1 className="font-titulo text-3xl font-extrabold tracking-tight">{f.nome}</h1>
            <p className="meta mt-1 flex items-center gap-2">
              <Situacao valor={f.situacao} /> porte {f.porte} · {f.estado}
            </p>
          </header>
          <Quadro slug={f.slug} />
          <Ficha f={f} />
        </>
      )}
    </section>
  );
}
