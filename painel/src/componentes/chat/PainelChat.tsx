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
    return <li className="balao-voce ml-8 self-end whitespace-pre-wrap rounded-2xl rounded-br-md px-3 py-2 text-sm text-blue-50">{m.texto}</li>;
  }
  return (
    <li className="balao-assistente mr-4 rounded-2xl rounded-bl-md px-3 py-2 text-sm">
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
    <aside aria-label="Chat copiloto" className="vidro-painel fixed bottom-1.5 right-1.5 top-1.5 z-30 flex w-[calc(100%-0.75rem)] max-w-[25.5rem] flex-col overflow-hidden rounded-[14px]">
      <header className="vidro-cabecalho flex h-12 shrink-0 items-center justify-between px-4">
        <h2 className="rotulo-secao flex items-center gap-2"><span className="ponto ponto-vivo" aria-hidden="true" />Copiloto</h2>
        <button className="grid size-9 place-items-center rounded-lg text-grafite transition-colors hover:bg-white/10 hover:text-tinta" onClick={aoFechar} aria-label="Fechar o chat"><X size={16} aria-hidden="true" /></button>
      </header>
      <ul aria-live="polite" aria-label="Conversa" className="flex min-h-0 flex-1 list-none flex-col gap-3 overflow-y-auto px-4 py-3">
        {mensagens.length === 0 && <li className="text-sm text-grafite">Pergunte sobre as notas, os projetos e as demandas que você pode ver. O chat só responde: não executa ações.</li>}
        {mensagens.map((m) => <Balao key={m.id} m={m} papel={papel} />)}
        {enviando && <li className="carregando flex items-center gap-2"><span className="ponto ponto-vivo animate-pulse" aria-hidden="true" />Pensando…</li>}
        <li ref={fim} aria-hidden="true" />
      </ul>
      <div className="shrink-0 space-y-2 border-t border-white/[0.07] bg-white/[0.02] p-4">
        {contexto && (
          <p className="meta flex items-center gap-2">
            Contexto: <span className="rounded-full border border-emerald-500/20 bg-emerald-500/10 px-2 py-0.5 font-mono text-emerald-300">{contexto}</span>
            <button className="text-carimbo underline" onClick={() => setSemContexto(true)}>Limpar contexto</button>
          </p>
        )}
        {erro && <p className="aviso" role="alert">{erro}</p>}
        <label className="sr-only" htmlFor="chat-pergunta">Sua pergunta</label>
        <textarea
          id="chat-pergunta" className="campo resize-none rounded-xl" rows={3} value={texto} disabled={enviando || bloqueado}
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
