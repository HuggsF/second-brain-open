import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { api } from "../../api/cliente.ts";
import type { ErroDaApi } from "../../api/cliente.ts";
import { NOMES_FASE, TRILHAS, descreverMeta, itensDoPasso, rotuloDias, textoDaRecusa } from "../../quadro.ts";
import { Markdown } from "../../telas/comum.tsx";
import { Galeria } from "../artefatos/Galeria.tsx";

const ACOES: Record<string, { rotulo: string; carimbo: string }> = {
  bloquear: { rotulo: "Bloquear", carimbo: "Bloqueada" },
  desbloquear: { rotulo: "Desbloquear", carimbo: "Desbloqueada" },
  cancelar: { rotulo: "Cancelar demanda", carimbo: "Cancelada" },
};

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


function Meta({ meta }: { meta: any }) {
  const m = descreverMeta(meta);
  if (!m) return null;
  return (
    <section className="my-3 rounded-lg border border-dashed border-linha p-3 text-sm" aria-label="Metadados enriquecidos">
      <h4 className="font-semibold">Metadados <span className="meta font-normal">(só leitura, não afetam portões)</span></h4>
      <p>Origem: {m.origem}</p>
      {m.rotulos.length > 0 && <p>Rótulos: {m.rotulos.join(", ")}</p>}
      {m.conteudo.length > 0 && (
        <ul className="mt-1 list-disc pl-6">
          {m.conteudo.map((c, i) => <li key={i}>{c.modalidade}: {c.legenda ? `${c.legenda} · ` : ""}{c.ref}</li>)}
        </ul>
      )}
    </section>
  );
}

interface Props { id: string; aoMudar?: (id: string) => void; aoFechar?: () => void; comLink?: boolean }

export function DetalheDemanda({ id, aoMudar, aoFechar, comLink }: Props) {
  const [d, setD] = useState<any>(null);
  const [motivo, setMotivo] = useState("");
  const [recusa, setRecusa] = useState<{ titulo: string; itens: string[] } | null>(null);
  const [carimbo, setCarimbo] = useState("");
  const [ocupado, setOcupado] = useState(false);
  const [ausente, setAusente] = useState(false);
  const ref = useRef<HTMLElement>(null);

  useEffect(() => {
    setD(null);
    setRecusa(null);
    setMotivo("");
    setAusente(false);
    api.demanda(id).then(setD).catch((e: ErroDaApi) => (e.status === 404 ? setAusente(true) : setRecusa(textoDaRecusa(e, ""))));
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
      aoMudar?.(nova.id);
    } catch (e) {
      setRecusa(textoDaRecusa(e as ErroDaApi, destino));
    } finally {
      setOcupado(false);
    }
  }

  if (ausente) return <p className="aviso" role="alert">Demanda não encontrada.</p>;
  if (!d) return recusa ? <p className="aviso">{recusa.titulo}</p> : <p className="carregando">Abrindo a demanda…</p>;
  const semMotivo = !motivo.trim();
  return (
    <article className="cartao relative mt-4" aria-labelledby="titulo-demanda" tabIndex={-1} ref={ref}>
      {carimbo && <div className="absolute right-4 top-4 rounded-lg bg-carimbo px-4 shadow-[0_0_24px_rgb(88_166_255/0.45)] py-2 font-titulo font-bold text-fundo" role="status">{carimbo}</div>}
      <div className="flex items-start justify-between">
        <p className="meta font-mono">{d.id} · {NOMES_FASE[d.fase as keyof typeof NOMES_FASE]} · {rotuloDias(d.dias)}</p>
        <span className="flex items-center gap-3">
          {comLink && <Link to={`/demandas/${encodeURIComponent(d.id)}`} className="text-sm text-carimbo underline">Abrir em página</Link>}
          {aoFechar && <button className="btn" onClick={aoFechar} aria-label="Fechar a demanda">×</button>}
        </span>
      </div>
      <h3 id="titulo-demanda" className="font-titulo text-xl font-bold">{d.titulo}</h3>
      {d.descricao && <Markdown texto={d.descricao} />}
      <Meta meta={d.meta} />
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
      <Galeria tipo="demanda" alvo={d.id} />
    </article>
  );
}
