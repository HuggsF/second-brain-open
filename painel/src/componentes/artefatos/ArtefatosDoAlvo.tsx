import { useEffect, useState } from "react";
import { api } from "../../api/cliente.ts";
import { tamanhoLegivel } from "../../quadro.ts";

// Galeria enxuta: só lista e abre. O envio vem com o painel de Artefatos.
export function ArtefatosDoAlvo({ tipo, alvo }: { tipo: "chamado" | "demanda"; alvo: string }) {
  const [lista, setLista] = useState<any[] | null>(null);
  const [erro, setErro] = useState("");
  useEffect(() => {
    setLista(null);
    setErro("");
    api.artefatos(tipo, alvo).then((r: { artefatos: any[] }) => setLista(r.artefatos)).catch((e: Error) => setErro(e.message));
  }, [tipo, alvo]);

  return (
    <section className="mt-4" aria-label="Artefatos">
      <h4 className="mb-2 text-sm font-semibold">Artefatos {lista && `(${lista.length})`}</h4>
      {erro && <p className="aviso">{erro}</p>}
      {!erro && !lista && <p className="carregando">Carregando artefatos…</p>}
      {lista?.length === 0 && <p className="meta">Nenhum artefato anexado.</p>}
      {lista && lista.length > 0 && (
        <ul className="grid gap-2 sm:grid-cols-2">
          {lista.map((a) => (
            <li key={`${a.sha256}-${a.nome}`} className="flex items-center gap-3 rounded-lg border border-linha p-2 text-sm">
              {a.mime?.startsWith("image/") && <img src={api.urlArtefato(a.sha256)} alt="" loading="lazy" className="size-12 rounded object-cover" />}
              <span className="min-w-0 flex-1">
                <a className="block truncate font-semibold text-carimbo underline" href={api.urlArtefato(a.sha256)} target="_blank" rel="noopener noreferrer">{a.nome}</a>
                <span className="meta">{a.mime} · {tamanhoLegivel(a.tamanho)}</span>
              </span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
