import { useCallback, useEffect, useState } from "react";
import { api } from "../../api/cliente.ts";
import type { Artefato, TipoDoAlvo } from "../../api/tipos.ts";
import { tamanhoLegivel } from "../../quadro.ts";
import { Envio } from "./Envio.tsx";
import { Leitor } from "./Leitor.tsx";

export function Grade({ itens, rotulo }: { itens: Artefato[]; rotulo?: (a: Artefato) => string }) {
  const [aberto, setAberto] = useState<Artefato | null>(null);
  const fechar = useCallback(() => setAberto(null), []);
  return (
    <>
      <ul className="grid gap-2 sm:grid-cols-2">
        {itens.map((a, i) => (
          <li key={`${a.sha256}-${i}`}>
            <button type="button" onClick={() => setAberto(a)} className="flex w-full items-center gap-3 rounded-lg border border-linha p-2 text-left text-sm hover:bg-papel">
              {a.mime.startsWith("image/")
                ? <img src={api.urlArtefato(a.sha256)} alt="" loading="lazy" className="size-12 rounded object-cover" />
                : <span className="flex size-12 items-center justify-center rounded bg-papel text-xs font-bold" aria-hidden="true">PDF</span>}
              <span className="min-w-0 flex-1">
                <span className="block truncate font-semibold text-carimbo">{a.nome}</span>
                <span className="meta">{rotulo ? `${rotulo(a)} · ` : ""}{a.mime} · {tamanhoLegivel(a.tamanho)}</span>
              </span>
            </button>
          </li>
        ))}
      </ul>
      {aberto && <Leitor artefato={aberto} aoFechar={fechar} />}
    </>
  );
}

// Galeria única de um chamado ou de uma demanda, com o envio ligado ao mesmo alvo.
export function Galeria({ tipo, alvo, aoMudar }: { tipo: TipoDoAlvo; alvo: string; aoMudar?: () => void }) {
  const [lista, setLista] = useState<Artefato[] | null>(null);
  const [erro, setErro] = useState("");
  const carregar = useCallback(() => {
    setErro("");
    api.artefatos(tipo, alvo).then((r) => setLista(r.artefatos)).catch((e: Error) => setErro(e.message));
  }, [tipo, alvo]);
  useEffect(() => { setLista(null); carregar(); }, [carregar]);

  return (
    <section className="mt-4" aria-label="Artefatos">
      <h4 className="mb-2 text-sm font-semibold">Artefatos {lista && `(${lista.length})`}</h4>
      {erro && <p className="aviso">{erro}</p>}
      {!erro && !lista && <p className="carregando">Carregando artefatos…</p>}
      {lista?.length === 0 && <p className="meta mb-2">Nenhum artefato anexado.</p>}
      {lista && lista.length > 0 && <div className="mb-3"><Grade itens={lista} /></div>}
      <Envio tipo={tipo} alvo={alvo} aoEnviar={() => { carregar(); aoMudar?.(); }} />
    </section>
  );
}
