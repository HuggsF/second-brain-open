import { useEffect, useState, type ReactNode } from "react";
import { api } from "../api/cliente.ts";
import type { ErroDaApi } from "../api/cliente.ts";
import { NOMES_FASE, TRILHAS } from "../quadro.ts";
import { Caminho } from "../componentes/demandas/DetalheDemanda.tsx";

const PERGUNTAS = [
  ["t1", "Muda uma regra de negócio?"],
  ["t2", "Cria ou muda uma tela?"],
  ["t3", "Integra com outro sistema ou roda sozinho?"],
  ["t4", "É pequena (até 8 horas)?"],
];

const Pagina = ({ children }: { children: ReactNode }) => (
  <main className="mx-auto min-h-screen max-w-2xl space-y-4 bg-papel px-6 py-10 font-texto text-tinta">{children}</main>
);
const Carimbo = ({ children }: { children: ReactNode }) => (
  <p className="inline-block rounded-lg bg-carimbo px-4 shadow-[0_0_24px_rgb(88_166_255/0.45)] py-1 font-titulo font-bold text-fundo">{children}</p>
);
const Titulo = ({ children }: { children: ReactNode }) => <h1 className="font-titulo text-2xl font-extrabold">{children}</h1>;
const AbrirPainel = () => <p><a className="text-carimbo underline" href="/">Abrir o painel</a></p>;

// Página aberta pelo link do Telegram: mostra a triagem e aprova, troca a trilha ou devolve com motivo.
export default function Confirmar({ codigo }: { codigo: string }) {
  const [dados, setDados] = useState<any>(null);
  const [erro, setErro] = useState("");
  const [trilha, setTrilha] = useState("");
  const [devolvendo, setDevolvendo] = useState(false);
  const [motivo, setMotivo] = useState("");
  const [ocupado, setOcupado] = useState(false);
  const [feito, setFeito] = useState<any>(null);

  useEffect(() => {
    api.confirmacao(codigo)
      .then((d: any) => {
        setDados(d);
        if (d.triagem) setTrilha(d.triagem.trilha || d.triagem.trilha_sugerida || "");
      })
      .catch((e: Error) => setErro(e.message));
  }, [codigo]);

  async function responder(corpo: unknown) {
    setOcupado(true);
    setErro("");
    try {
      setFeito(await api.responder(codigo, corpo));
    } catch (e) {
      const { message, dados: d } = e as ErroDaApi;
      const faltando = d?.faltando as string[] | undefined;
      setErro(faltando?.length ? `${message}: ${faltando.join("; ")}` : message);
    } finally {
      setOcupado(false);
    }
  }

  if (feito && dados?.tipo === "briefing") {
    return (
      <Pagina>
        <Carimbo>Avaliado</Carimbo>
        <Titulo>{dados.descricao}</Titulo>
        <p>Obrigado: {feito.avaliados} {feito.avaliados === 1 ? "item avaliado" : "itens avaliados"}.</p>
        <AbrirPainel />
      </Pagina>
    );
  }
  if (feito && dados?.tipo === "acao") {
    return (
      <Pagina>
        <Carimbo>{feito.resposta === "aprovada" ? "Aprovada" : "Recusada"}</Carimbo>
        <Titulo>{feito.descricao}</Titulo>
        {feito.execucao && <p>A execução agora está em <strong>{feito.execucao.replace("_", " ")}</strong>.</p>}
        <AbrirPainel />
      </Pagina>
    );
  }
  if (feito) {
    const d = feito.demanda;
    return (
      <Pagina>
        <Carimbo>{feito.resposta === "aprovada" ? "Aprovada" : "Devolvida"}</Carimbo>
        <Titulo>{d.id} · {d.titulo}</Titulo>
        <p>Agora em <strong>{NOMES_FASE[d.fase as keyof typeof NOMES_FASE]}</strong>.</p>
        {feito.aviso && <p className="aviso">{feito.aviso}</p>}
        <AbrirPainel />
      </Pagina>
    );
  }
  if (erro && !dados) return <Pagina><p className="aviso" role="alert">{erro}</p></Pagina>;
  if (!dados) return <Pagina><p className="carregando">Carregando…</p></Pagina>;

  if (dados.tipo === "briefing") {
    return <AvaliarBriefing dados={dados} ocupado={ocupado} erro={erro} enviar={(notas) => responder({ resposta: "avaliada", notas })} />;
  }
  if (dados.tipo === "acao") {
    return (
      <Pagina>
        <p className="meta">Ação esperando você · vence em {new Date(dados.expira).toLocaleString("pt-BR")}</p>
        <Titulo>{dados.demanda || `Execução ${dados.execucao_id ?? ""}`}</Titulo>
        <p>{dados.descricao}</p>
        {dados.pendente && <pre className="overflow-x-auto rounded-lg bg-folha p-3 text-xs">{dados.pendente.ferramenta} {dados.pendente.argumentos}</pre>}
        {dados.custo > 0 && <p className="text-sm text-grafite">Custo estimado: US$ {dados.custo.toFixed(4)}</p>}
        {erro && <p className="aviso" role="alert">{erro}</p>}
        <div className="flex gap-2">
          <button className="btn-aprovar" disabled={ocupado} onClick={() => responder({ resposta: "aprovada" })}>Aprovar</button>
          <button className="btn-recusar" disabled={ocupado} onClick={() => responder({ resposta: "recusada" })}>Recusar</button>
        </div>
      </Pagina>
    );
  }
  const { demanda: d, triagem: t } = dados;
  const escolhida = TRILHAS[trilha as keyof typeof TRILHAS];
  const sugerida = t.trilha || t.trilha_sugerida || "";
  const fixa = Boolean(t.trilha); // trilha já gravada só muda pela CLI, com motivo
  return (
    <Pagina>
      <p className="meta">Triagem esperando você · vence em {new Date(dados.expira).toLocaleString("pt-BR")}</p>
      <Titulo>{d.id} · {d.titulo}</Titulo>
      <ul className="space-y-1">
        {PERGUNTAS.map(([k, pergunta]) => <li key={k}>{pergunta} <strong>{t[k] ? "sim" : "não"}</strong></li>)}
      </ul>
      {t.justificativa && <p className="text-sm text-grafite">{t.justificativa}</p>}
      <label className="block text-sm font-semibold">
        Trilha {sugerida && <span className="meta">(sugerida: {TRILHAS[sugerida as keyof typeof TRILHAS]?.nome || sugerida})</span>}
        <select className="campo mt-1 font-normal" value={trilha} onChange={(e) => setTrilha(e.target.value)} disabled={fixa || ocupado}>
          {!trilha && <option value="">escolha</option>}
          {Object.entries(TRILHAS).map(([k, v]) => <option key={k} value={k}>{v.nome}</option>)}
        </select>
      </label>
      {escolhida && <p className="text-sm">{escolhida.explica}</p>}
      <h2 className="font-titulo text-lg font-bold">O que cada passagem vai cobrar</h2>
      <Caminho passos={dados.caminho} />
      {erro && <p className="aviso" role="alert">{erro}</p>}
      {devolvendo ? (
        <div className="space-y-2">
          <label className="block text-sm font-semibold">
            Por que devolver?
            <textarea className="campo mt-1 font-normal" value={motivo} onChange={(e) => setMotivo(e.target.value)} rows={3} />
          </label>
          <div className="flex gap-2">
            <button className="btn-recusar" disabled={ocupado || !motivo.trim()} onClick={() => responder({ resposta: "devolvida", motivo })}>Devolver</button>
            <button className="btn" disabled={ocupado} onClick={() => setDevolvendo(false)}>Voltar</button>
          </div>
        </div>
      ) : (
        <div className="flex gap-2">
          <button className="btn-aprovar" disabled={ocupado || !trilha} onClick={() => responder({ resposta: "aprovada", trilha })}>
            Aprovar{escolhida ? ` com a trilha ${escolhida.nome}` : ""}
          </button>
          <button className="btn-recusar" disabled={ocupado} onClick={() => setDevolvendo(true)}>Devolver com motivo</button>
        </div>
      )}
    </Pagina>
  );
}

// Briefing: cada item é útil ou não; a concordância do mês sai dessas notas.
function AvaliarBriefing({ dados, ocupado, erro, enviar }: { dados: any; ocupado: boolean; erro: string; enviar: (n: Record<number, boolean>) => void }) {
  const [notas, setNotas] = useState<Record<number, boolean>>({});
  const completo = dados.itens.every((i: any) => typeof notas[i.ordem] === "boolean");
  return (
    <Pagina>
      <p className="meta">Avaliação do briefing · vence em {new Date(dados.expira).toLocaleString("pt-BR")}</p>
      <Titulo>{dados.descricao}</Titulo>
      <ol className="space-y-4">
        {dados.itens.map((i: any) => (
          <li key={i.ordem}>
            <p>{i.texto}</p>
            <div className="mt-2 flex gap-2">
              <button className={notas[i.ordem] === true ? "btn-aprovar" : "btn"} aria-pressed={notas[i.ordem] === true}
                onClick={() => setNotas({ ...notas, [i.ordem]: true })}>Útil</button>
              <button className={notas[i.ordem] === false ? "btn-aprovar" : "btn"} aria-pressed={notas[i.ordem] === false}
                onClick={() => setNotas({ ...notas, [i.ordem]: false })}>Não era prioridade</button>
            </div>
          </li>
        ))}
      </ol>
      {erro && <p className="aviso" role="alert">{erro}</p>}
      <button className="btn-aprovar" disabled={ocupado || !completo} onClick={() => enviar(notas)}>Enviar avaliação</button>
    </Pagina>
  );
}
