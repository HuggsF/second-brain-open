import { useCallback, useEffect, useState } from "react";
import { api } from "../../api/cliente.ts";
import { filtrarFases, montarQuadro, rotuloDias, totalDeCartoes } from "../../quadro.ts";
import { DetalheDemanda } from "./DetalheDemanda.tsx";
import { useInclinacao } from "../useInclinacao.ts";
import { Ban, CheckCheck, Eye, FileCode, FileText, Inbox, Lock, Search, Zap, type LucideIcon } from "lucide-react";

const SELO: Record<string, string> = { green: "em dia", yellow: "parada há alguns dias", red: "parada há muito tempo" };
const PONTO_SELO: Record<string, string> = { green: "ponto-ok", yellow: "ponto-atencao", red: "ponto-critico" };
const BORDA_SELO: Record<string, string> = { green: "border-l-emerald-500/70", yellow: "border-l-amber-500/80", red: "border-l-red-500/80" };

// Cor de cada fase: feixe no topo da coluna e selo do ícone.
const FASE: Record<string, { feixe: string; selo: string; Icone: LucideIcon }> = {
  intake: { feixe: "from-rose-500/60 via-pink-500/30", selo: "border-rose-500/30 bg-rose-500/15 text-rose-300", Icone: Inbox },
  spike: { feixe: "from-cyan-500/60 via-blue-500/30", selo: "border-cyan-500/30 bg-cyan-500/15 text-cyan-300", Icone: Search },
  spec: { feixe: "from-violet-500/60 via-purple-500/30", selo: "border-violet-500/30 bg-violet-500/15 text-violet-300", Icone: FileCode },
  dev: { feixe: "from-amber-500/60 via-orange-500/30", selo: "border-amber-500/30 bg-amber-500/15 text-amber-300", Icone: Zap },
  review: { feixe: "from-emerald-500/60 via-teal-500/30", selo: "border-emerald-500/30 bg-emerald-500/15 text-emerald-300", Icone: Eye },
  done: { feixe: "from-emerald-500/60 via-teal-500/30", selo: "border-emerald-500/30 bg-emerald-500/15 text-emerald-300", Icone: CheckCheck },
  blocked: { feixe: "from-red-500/60 via-red-400/30", selo: "border-red-500/30 bg-red-500/15 text-red-300", Icone: Lock },
  cancelled: { feixe: "from-zinc-500/50 via-zinc-400/20", selo: "border-zinc-500/20 bg-zinc-500/10 text-zinc-300", Icone: Ban },
};

// Quem está com a demanda: agente trabalhando (verde), você (azul), ninguém (âmbar: parada).
const PONTO_QUEM: Record<string, string> = { você: "bg-carimbo", ninguém: "ponto-atencao" };

function Atuacao({ a }: { a?: { quem: string; faz: string; desde: string } | null }) {
  if (!a) return null;
  const desde = a.desde ? ` desde ${new Date(a.desde).toLocaleString("pt-BR", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" })}` : "";
  return (
    <span className="meta mt-1.5 flex items-center gap-1.5">
      <span className={`ponto ${PONTO_QUEM[a.quem] || "ponto-ok"}`} aria-hidden="true" />
      <span><strong className="font-semibold text-tinta/90">{a.quem === "ninguém" ? "Sem dono" : a.quem === "você" ? "Com você" : a.quem}</strong> · {a.faz}{desde}</span>
    </span>
  );
}

function Cartao({ cartao, aberto, movido, aoAbrir, comProjeto }: { cartao: any; aberto: boolean; movido: boolean; aoAbrir: (id: string) => void; comProjeto: boolean }) {
  const inclina = useInclinacao<HTMLButtonElement>(4);
  return (
    <li>
      <button
        {...inclina}
        className={`vidro vidro-vivo inclina group relative block w-full overflow-hidden rounded-2xl border-l-2 p-3 text-left ${BORDA_SELO[cartao.selo] || "border-l-white/15"} ${aberto ? "!border-carimbo/50 ring-1 ring-carimbo/40" : ""} ${movido ? "!bg-carimbo-claro" : ""}`}
        onClick={() => aoAbrir(cartao.id)} aria-expanded={aberto}
      >
        <span className="reflexo" aria-hidden="true" />
        <span className="flex items-start gap-2.5">
          <span className="relative mt-0.5 grid size-6 shrink-0 place-items-center rounded-lg border border-white/15 bg-gradient-to-br from-amber-200/20 via-white/10 to-white/5 transition-transform group-hover:scale-105" aria-hidden="true">
            <FileText className="size-3.5 text-amber-200/90" />
          </span>
          <span className="min-w-0 flex-1">
            <span className="block text-[14px] font-semibold leading-snug text-tinta">{cartao.titulo}</span>
            {comProjeto && cartao.projeto && <span className="meta mt-0.5 block truncate">{cartao.projeto}</span>}
          </span>
        </span>
        <span className="mt-2 flex flex-wrap items-center gap-2">
          <span className="rounded border border-white/[0.09] bg-white/[0.06] px-1.5 py-0.5 font-mono text-[11px] text-grafite">{cartao.id}</span>
          <span className="meta flex items-center gap-1.5">
            <span className={`ponto ${PONTO_SELO[cartao.selo] || "bg-grafite"}`} role="img" aria-label={SELO[cartao.selo]} title={SELO[cartao.selo]} />
            {rotuloDias(cartao.dias)}
          </span>
        </span>
        <Atuacao a={cartao.atuacao} />
        {cartao.aguardando && <span className="meta mt-1.5 block">aguardando: {cartao.aguardando}</span>}
      </button>
    </li>
  );
}

function Coluna({ coluna, aberta, movida, aoAbrir, comProjeto }: { coluna: any; aberta: string; movida: string; aoAbrir: (id: string) => void; comProjeto: boolean }) {
  const cor = FASE[coluna.fase] ?? FASE.intake;
  return (
    <section className="vidro-coluna group relative flex min-w-[16rem] flex-1 flex-col rounded-2xl p-2" aria-label={`${coluna.nome}, ${coluna.cartoes.length}`}>
      <span className={`feixe bg-gradient-to-r to-transparent ${cor.feixe}`} aria-hidden="true" />
      <h3 className="mb-3 mt-1 flex items-center gap-2 px-1">
        <span className={`selo-fase ${cor.selo}`} aria-hidden="true"><cor.Icone className="size-3.5" /></span>
        <span className="text-xs font-bold uppercase tracking-wider text-tinta/80">{coluna.nome}</span>
        <span className="contador">{coluna.cartoes.length}</span>
      </h3>
      {coluna.cartoes.length === 0
        ? <p className="grid h-24 place-items-center rounded-2xl border border-dashed border-white/[0.08] bg-white/[0.015] px-4 text-center text-xs italic text-grafite">Nada aqui</p>
        : (
          <ul className="space-y-3">
            {coluna.cartoes.map((c: any) => <Cartao key={c.id} cartao={c} aberto={c.id === aberta} movido={c.id === movida} aoAbrir={aoAbrir} comProjeto={comProjeto} />)}
          </ul>
        )}
    </section>
  );
}

// Sem `slug` mostra as demandas de todos os projetos que o papel pode ver (o filtro é do backend).
export function Quadro({ slug }: { slug?: string }) {
  const [fases, setFases] = useState<any>(null);
  const [aberta, setAberta] = useState("");
  const [movida, setMovida] = useState("");
  const [erro, setErro] = useState("");
  const [busca, setBusca] = useState("");
  const carregar = useCallback(() => api.demandas(slug).then((r: { fases: any }) => setFases(r.fases)).catch((e: Error) => setErro(e.message)), [slug]);
  useEffect(() => { setFases(null); setAberta(""); void carregar(); }, [carregar]);

  if (erro) return <p className="aviso">{erro}</p>;
  if (fases === null) return <p className="carregando">Montando o quadro…</p>;
  const { colunas, faixa } = montarQuadro(filtrarFases(fases, busca));
  const naFaixa = faixa.reduce((s, c) => s + c.cartoes.length, 0);
  const mudou = (id: string) => {
    setMovida(id);
    setTimeout(() => setMovida(""), 400);
    void carregar();
  };
  const props = { aberta, movida, comProjeto: !slug, aoAbrir: (id: string) => setAberta((a) => (a === id ? "" : id)) };
  return (
    <>
      <div className="mb-3 flex items-center gap-3">
        <input className="campo max-w-xs" type="search" value={busca} onChange={(e) => setBusca(e.target.value)} aria-label="Filtrar demandas" placeholder="Filtrar por código ou título" />
        <span className="meta">{totalDeCartoes(fases)} demandas</span>
      </div>
      <div className="flex gap-3 overflow-x-auto pb-2 pt-1">
        {colunas.map((c) => <Coluna key={c.fase} coluna={c} {...props} />)}
      </div>
      <details className="mt-3" open={naFaixa > 0 && faixa.some((c) => c.cartoes.some((x: any) => x.id === aberta))}>
        <summary className="rotulo-secao cursor-pointer py-2 hover:text-tinta">Bloqueadas e canceladas ({naFaixa})</summary>
        <div className="mt-2 flex gap-3 overflow-x-auto">
          {faixa.map((c) => <Coluna key={c.fase} coluna={c} {...props} />)}
        </div>
      </details>
      {aberta && <DetalheDemanda id={aberta} aoMudar={mudou} aoFechar={() => setAberta("")} comLink />}
    </>
  );
}
