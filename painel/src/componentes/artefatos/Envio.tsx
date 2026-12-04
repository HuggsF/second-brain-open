import { useRef, useState } from "react";
import { api } from "../../api/cliente.ts";
import type { TipoDoAlvo } from "../../api/tipos.ts";
import { conferirArquivo } from "../../envio.ts";

// Arrastar ou escolher. A conferência daqui é só conforto: o servidor confere pela assinatura e a recusa dele aparece como veio.
export function Envio({ tipo, alvo, aoEnviar }: { tipo: TipoDoAlvo; alvo: string; aoEnviar: () => void }) {
  const entrada = useRef<HTMLInputElement>(null);
  const [sobre, setSobre] = useState(false);
  const [enviando, setEnviando] = useState(false);
  const [erro, setErro] = useState("");

  async function enviar(arquivos: FileList | File[]) {
    setErro("");
    setEnviando(true);
    for (const a of Array.from(arquivos)) {
      const recusa = conferirArquivo(a);
      if (recusa) { setErro(`${a.name}: ${recusa}`); continue; }
      try { await api.enviarArtefato(a, tipo, alvo); } catch (e) { setErro(`${a.name}: ${(e as Error).message}`); }
    }
    setEnviando(false);
    if (entrada.current) entrada.current.value = "";
    aoEnviar();
  }

  return (
    <div>
      <div
        onDragOver={(e) => { e.preventDefault(); setSobre(true); }}
        onDragLeave={() => setSobre(false)}
        onDrop={(e) => { e.preventDefault(); setSobre(false); void enviar(e.dataTransfer.files); }}
        className={`rounded-lg border-2 border-dashed p-4 text-center text-sm ${sobre ? "border-carimbo bg-carimbo-claro" : "border-linha"}`}
      >
        <p className="mb-2">Arraste PNG, JPEG, WEBP ou PDF (até 20 MB) ou</p>
        <button type="button" className="btn" disabled={enviando} onClick={() => entrada.current?.click()}>
          {enviando ? "Enviando…" : "Escolher arquivo"}
        </button>
        <input ref={entrada} type="file" multiple hidden accept=".png,.jpg,.jpeg,.webp,.pdf,image/png,image/jpeg,image/webp,application/pdf"
          aria-label="Escolher arquivo para enviar" onChange={(e) => e.target.files && void enviar(e.target.files)} />
      </div>
      {erro && <p className="aviso mt-2" role="alert">{erro}</p>}
    </div>
  );
}
