import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { Link, useMatch } from "react-router";
import { X } from "lucide-react";
import { useChat, type FonteDoChat, type MensagemDoChat } from "../../stores/chat.ts";
import { LIMITE_PERGUNTA, formatarCusto } from "../../chat.ts";
import { destinoDaFonte } from "../../busca.ts";
import { Markdown } from "../../telas/comum.tsx";
import type { Papel } from "../../api/tipos.ts";

function Fonte({ fonte, papel }: { fonte: FonteDoChat; papel: Papel }) {
  const nome = fonte.doc_title || fonte.file_path;
  const destino = destinoDaFonte(fonte.file_path);
  const classe = "text-carimbo underline";
  if (destino.tipo === "projeto") return <Link className={classe} to={`/projetos/${encodeURIComponent(destino.slug)}`}>{nome}</Link>;
  // a leitura de notas é só do mantenedor; para a colaboradora a fonte aparece sem link
  if (destino.tipo === "nota" && papel === "mantenedor") return <Link className={classe} to={`/notas?caminho=${encodeURIComponent(destino.caminho)}`}>{nome}</Link>;
  return <span>{nome}</span>;
}

function Balao({ m, papel }: { m: MensagemDoChat; papel: Papel }) {
  if (m.de === "voce") {
    return <li className="ml-8 self-end whitespace-pre-wrap rounded-xl bg-carimbo-claro px-3 py-2 text-sm">{m.texto}</li>;
  }
  return (
    <li className="mr-4 rounded-xl border border-linha bg-folha px-3 py-2 text-sm">
      <Markdown texto={m.texto} />
      {m.fontes && m.fontes.length > 0 && (
        <p className="meta mt-2">Fontes: {m.fontes.map((f, i) => <span key={f.file_path + i}>{i > 0 && ", "}<Fonte fonte={f} papel={papel} /></span>)}</p>
      )}
      {m.custo !== undefined && <p className="meta mt-1">Custo: {formatarCusto(m.custo)}</p>}
    </li>
  );
}

export function PainelChat({ papel, aoFechar }: { papel: Papel; aoFechar: () => void }) {
  const { mensagens, enviando, bloqueado, erro, enviar } = useChat();
  const idAberto = useMatch("/demandas/:id")?.params.id;
  const [semContexto, setSemContexto] = useState(false);
  const [texto, setTexto] = useState("");
  const fim = useRef<HTMLLIElement>(null);
  useEffect(() => setSemContexto(false), [idAberto]);
  useEffect(() => { fim.current?.scrollIntoView?.({ block: "end" }); }, [mensagens.length, enviando]);
  const contexto = semContexto ? undefined : idAberto;
  const passou = texto.length > LIMITE_PERGUNTA;

  const mandar = async () => {
    if (!texto.trim() || passou) return;
    if (await enviar(texto, contexto)) setTexto("");
  };
  const teclar = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); void mandar(); }
  };

  return (
    <aside aria-label="Chat copiloto" className="fixed inset-y-0 right-0 z-30 flex w-full max-w-md flex-col border-l border-linha bg-papel shadow-xl">
      <header className="flex h-14 shrink-0 items-center justify-between px-4">
        <h2 className="font-titulo text-lg font-bold">Copiloto</h2>
        <button className="btn grid size-10 place-items-center !px-0" onClick={aoFechar} aria-label="Fechar o chat"><X size={18} aria-hidden="true" /></button>
      </header>
      <ul aria-live="polite" aria-label="Conversa" className="flex min-h-0 flex-1 list-none flex-col gap-3 overflow-y-auto px-4 pb-3">
        {mensagens.length === 0 && <li className="text-sm text-grafite">Pergunte sobre as notas, os projetos e as demandas que você pode ver. O chat só responde: não executa ações.</li>}
        {mensagens.map((m) => <Balao key={m.id} m={m} papel={papel} />)}
        {enviando && <li className="carregando">Pensando…</li>}
        <li ref={fim} aria-hidden="true" />
      </ul>
      <div className="shrink-0 space-y-2 border-t border-linha p-4">
        {contexto && (
          <p className="meta flex items-center gap-2">
            Contexto: {contexto}
            <button className="text-carimbo underline" onClick={() => setSemContexto(true)}>Limpar contexto</button>
          </p>
        )}
        {erro && <p className="aviso" role="alert">{erro}</p>}
        <label className="sr-only" htmlFor="chat-pergunta">Sua pergunta</label>
        <textarea
          id="chat-pergunta" className="campo resize-none" rows={3} value={texto} disabled={enviando || bloqueado}
          onChange={(e) => setTexto(e.target.value)} onKeyDown={teclar}
          placeholder={bloqueado ? "Envio indisponível até recarregar a página" : "Enter envia, Shift+Enter quebra a linha"}
        />
        <div className="flex items-center justify-between">
          <span className={`text-xs ${passou ? "font-semibold text-alerta" : "text-grafite"}`}>{texto.length}/{LIMITE_PERGUNTA}</span>
          <button className="btn-aprovar" onClick={() => void mandar()} disabled={enviando || bloqueado || !texto.trim() || passou}>Enviar</button>
        </div>
      </div>
    </aside>
  );
}
