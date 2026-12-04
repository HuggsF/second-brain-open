import { useEffect } from "react";
import { X } from "lucide-react";
import { api } from "../../api/cliente.ts";
import type { Artefato } from "../../api/tipos.ts";
import { formatarTamanho, modoDoLeitor } from "./modo.ts";

// Imagem em tela cheia; o resto (PDF) vira cartão: a rota do artefato manda X-Frame-Options: DENY, então iframe não serve.
export function Leitor({ artefato, aoFechar }: { artefato: Artefato; aoFechar: () => void }) {
  useEffect(() => {
    const tecla = (e: KeyboardEvent) => e.key === "Escape" && aoFechar();
    window.addEventListener("keydown", tecla);
    return () => window.removeEventListener("keydown", tecla);
  }, [aoFechar]);
  const url = api.urlArtefato(artefato.sha256);
  return (
    <div role="dialog" aria-modal="true" aria-label={`Leitor: ${artefato.nome}`} className="fixed inset-0 z-50 flex flex-col bg-fundo/90 backdrop-blur-md p-4">
      <div className="mb-3 flex items-center gap-3 text-tinta">
        <span className="min-w-0 flex-1 truncate text-sm font-semibold">{artefato.nome}</span>
        <a href={url} target="_blank" rel="noopener noreferrer" className="text-sm underline">Abrir em nova aba</a>
        <button type="button" autoFocus onClick={aoFechar} aria-label="Fechar leitor" className="btn flex items-center gap-1">
          <X size={16} aria-hidden="true" /> Fechar
        </button>
      </div>
      <div className="flex min-h-0 flex-1 items-center justify-center" onClick={aoFechar}>
        {modoDoLeitor(artefato.mime) === "imagem" ? (
          <img src={url} alt={artefato.nome} className="max-h-full max-w-full object-contain" onClick={(e) => e.stopPropagation()} />
        ) : (
          <div className="max-w-md rounded-lg border border-linha space-y-3 bg-folha p-5 text-tinta" onClick={(e) => e.stopPropagation()}>
            <p className="break-all text-sm font-semibold">{artefato.nome}</p>
            <p className="text-sm">{formatarTamanho(artefato.tamanho)} · O PDF abre fora do painel.</p>
            <div className="flex gap-3 text-sm">
              <a href={url} target="_blank" rel="noopener noreferrer" className="btn inline-flex items-center">Abrir em nova aba</a>
              <a href={url} download={artefato.nome} className="btn inline-flex items-center">Baixar</a>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
