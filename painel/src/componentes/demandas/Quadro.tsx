import { useCallback, useEffect, useState } from "react";
import { api } from "../../api/cliente.ts";
import { filtrarFases, montarQuadro, rotuloDias, totalDeCartoes } from "../../quadro.ts";
import { DetalheDemanda } from "./DetalheDemanda.tsx";

const SELO: Record<string, string> = { green: "em dia", yellow: "parada há alguns dias", red: "parada há muito tempo" };
const COR_SELO: Record<string, string> = { green: "bg-green-500", yellow: "bg-amber-400", red: "bg-alerta" };

function Cartao({ cartao, aberto, movido, aoAbrir, comProjeto }: { cartao: any; aberto: boolean; movido: boolean; aoAbrir: (id: string) => void; comProjeto: boolean }) {
  return (
    <li>
      <button
        className={`block w-full rounded-lg border bg-folha p-3 text-left transition-colors ${aberto ? "border-carimbo" : "border-linha"} ${movido ? "bg-carimbo-claro" : ""}`}
        onClick={() => aoAbrir(cartao.id)} aria-expanded={aberto}
      >
        <span className="meta block font-mono">{cartao.id}</span>
        <span className="block text-sm font-semibold">{cartao.titulo}</span>
        {comProjeto && cartao.projeto && <span className="meta block">{cartao.projeto}</span>}
        <span className="meta mt-1 flex items-center gap-2">
          <span className={`size-2.5 rounded-full ${COR_SELO[cartao.selo] || "bg-grafite"}`} role="img" aria-label={SELO[cartao.selo]} title={SELO[cartao.selo]} />
          {rotuloDias(cartao.dias)}
        </span>
        {cartao.aguardando && <span className="meta block">aguardando: {cartao.aguardando}</span>}
      </button>
    </li>
  );
}

function Coluna({ coluna, aberta, movida, aoAbrir, comProjeto }: { coluna: any; aberta: string; movida: string; aoAbrir: (id: string) => void; comProjeto: boolean }) {
  return (
    <section className="min-w-48 rounded-xl bg-papel p-2" aria-label={`${coluna.nome}, ${coluna.cartoes.length}`}>
      <h3 className="mb-2 flex justify-between px-1 text-sm font-bold">{coluna.nome} <span className="meta">{coluna.cartoes.length}</span></h3>
      <ul className="space-y-2">
        {coluna.cartoes.map((c: any) => <Cartao key={c.id} cartao={c} aberto={c.id === aberta} movido={c.id === movida} aoAbrir={aoAbrir} comProjeto={comProjeto} />)}
      </ul>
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
      <div className="flex gap-3 overflow-x-auto pb-2">
        {colunas.map((c) => <Coluna key={c.fase} coluna={c} {...props} />)}
      </div>
      <details className="mt-3" open={naFaixa > 0 && faixa.some((c) => c.cartoes.some((x: any) => x.id === aberta))}>
        <summary className="cursor-pointer text-sm font-semibold">Bloqueadas e canceladas ({naFaixa})</summary>
        <div className="mt-2 flex gap-3 overflow-x-auto">
          {faixa.map((c) => <Coluna key={c.fase} coluna={c} {...props} />)}
        </div>
      </details>
      {aberta && <DetalheDemanda id={aberta} aoMudar={mudou} aoFechar={() => setAberta("")} comLink />}
    </>
  );
}
