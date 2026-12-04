import { useEffect } from "react";
import { X } from "lucide-react";
import { api } from "../../api/cliente.ts";
import type { Artefato } from "../../api/tipos.ts";

// Imagem em tela cheia; PDF em iframe com sandbox. O Chrome pode recusar PDF em iframe com sandbox,
// por isso o link para nova aba fica sempre à mão.
export function Leitor({ artefato, aoFechar }: { artefato: Artefato; aoFechar: () => void }) {
  useEffect(() => {
    const tecla = (e: KeyboardEvent) => e.key === "Escape" && aoFechar();
    window.addEventListener("keydown", tecla);
    return () => window.removeEventListener("keydown", tecla);
  }, [aoFechar]);
  const url = api.urlArtefato(artefato.sha256);
  return (
    <div role="dialog" aria-modal="true" aria-label={`Leitor: ${artefato.nome}`} className="fixed inset-0 z-50 flex flex-col bg-tinta/90 p-4">
      <div className="mb-3 flex items-center gap-3 text-folha">
        <span className="min-w-0 flex-1 truncate text-sm font-semibold">{artefato.nome}</span>
        <a href={url} target="_blank" rel="noopener noreferrer" className="text-sm underline">Abrir em nova aba</a>
        <button type="button" autoFocus onClick={aoFechar} aria-label="Fechar leitor" className="btn flex items-center gap-1">
          <X size={16} aria-hidden="true" /> Fechar
        </button>
      </div>
      <div className="flex min-h-0 flex-1 items-center justify-center" onClick={aoFechar}>
        {artefato.mime.startsWith("image/") ? (
          <img src={url} alt={artefato.nome} className="max-h-full max-w-full object-contain" onClick={(e) => e.stopPropagation()} />
        ) : (
          <iframe sandbox="" src={url} title={artefato.nome} className="size-full rounded-lg bg-folha" onClick={(e) => e.stopPropagation()} />
        )}
      </div>
    </div>
  );
}
