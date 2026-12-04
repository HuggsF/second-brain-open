import { useCallback, useEffect, useState } from "react";
import { api } from "../api/cliente.ts";
import { DuasColunas, Leitor, NOMES_DESTINO, Titulo, dataCurta } from "./comum.tsx";

interface Proposta { caminho: string; titulo: string; origem: string; coletado_em: string }

// Por que a proposta está aqui, dito pela origem que a gravou.
function motivo(origem: string): string {
  if (origem === "coletor") {
    return "O detector de recorrência viu este assunto em 3 dias diferentes dos últimos 14, nas suas mensagens do Telegram e nos commits. Ele pergunta se vale guardar; recusar também ensina: a taxa de aprovação mede se o detector serve.";
  }
  return `Um agente (${origem}) propôs esta nota. Nada entra no vault sem a sua decisão.`;
}

export function Caixa() {
  const [destinos, setDestinos] = useState<string[]>(Object.keys(NOMES_DESTINO));
  const [itens, setItens] = useState<Proposta[] | null>(null);
  const [aberta, setAberta] = useState("");
  const [destino, setDestino] = useState("notas");
  const [carimbo, setCarimbo] = useState("");
  const [erro, setErro] = useState("");
  const [ocupado, setOcupado] = useState(false);

  const carregar = useCallback(() => {
    api.propostas()
      .then((d: { propostas: Proposta[] }) => {
        setItens(d.propostas);
        setAberta((atual) => (d.propostas.some((p) => p.caminho === atual) ? atual : d.propostas[0]?.caminho || ""));
      })
      .catch((e: Error) => setErro(e.message));
  }, []);
  useEffect(() => {
    carregar();
    api.estado().then((e: { destinos?: string[] }) => e.destinos && setDestinos(e.destinos)).catch(() => {});
  }, [carregar]);

  async function decidir(acao: "aprovar" | "recusar") {
    setOcupado(true);
    setErro("");
    try {
      if (acao === "aprovar") await api.aprovar(aberta, destino);
      else await api.recusar(aberta);
      setCarimbo(acao === "aprovar" ? `Aprovada em ${NOMES_DESTINO[destino] || destino}` : "Recusada");
      setTimeout(() => { setCarimbo(""); carregar(); }, 900);
    } catch (e) {
      setErro((e as Error).message);
    } finally {
      setOcupado(false);
    }
  }

  let corpo;
  if (itens === null) corpo = erro ? <p className="aviso">{erro}</p> : <p className="carregando">Lendo a caixa de entrada…</p>;
  else if (itens.length === 0) {
    corpo = (
      <div className="cartao max-w-xl">
        <h2 className="font-titulo text-xl font-bold">Nada esperando você.</h2>
        <p className="mt-2 text-grafite">Aqui chegam as notas que os coletores e os agentes propõem. Nada entra no vault sem passar por você: aprovar guarda a nota, recusar arquiva sem apagar.</p>
      </div>
    );
  } else {
    const atual = itens.find((p) => p.caminho === aberta);
    corpo = (
      <DuasColunas
        lista={
          <ul aria-label="Propostas pendentes" className="space-y-1">
            {itens.map((p) => (
              <li key={p.caminho}>
                <button className={`item ${p.caminho === aberta ? "item-ativo" : ""}`} onClick={() => setAberta(p.caminho)} aria-current={p.caminho === aberta}>
                  <span className="block font-semibold">{p.titulo}</span>
                  <span className="meta">de {p.origem}, {dataCurta(p.coletado_em)}</span>
                </button>
              </li>
            ))}
          </ul>
        }
        mesa={
          <>
            {carimbo && <div className="absolute right-4 top-4 z-10 rounded-lg bg-carimbo px-4 shadow-[0_0_24px_rgb(88_166_255/0.45)] py-2 font-titulo font-bold text-fundo" role="status">{carimbo}</div>}
            <Leitor caminho={aberta}>
              {atual && (
                <div className="mb-4 space-y-3 border-b border-linha pb-4">
                  <p className="text-sm text-grafite"><span className="font-semibold text-tinta">Por que está aqui: </span>{motivo(atual.origem)}</p>
                  <fieldset className="flex flex-wrap items-center gap-2">
                    <legend className="meta mb-1">Guardar em</legend>
                    {destinos.map((d) => (
                      <label key={d} className={`cursor-pointer rounded-full border px-3 py-1 text-sm ${d === destino ? "border-carimbo bg-carimbo-claro text-carimbo" : "border-linha"}`}>
                        <input className="sr-only" type="radio" name="destino" value={d} checked={d === destino} onChange={() => setDestino(d)} />
                        {NOMES_DESTINO[d] || d}
                      </label>
                    ))}
                  </fieldset>
                  <div className="flex gap-2">
                    <button className="btn-aprovar" disabled={ocupado} onClick={() => decidir("aprovar")}>Aprovar em {NOMES_DESTINO[destino] || destino}</button>
                    <button className="btn-recusar" disabled={ocupado} onClick={() => decidir("recusar")}>Recusar</button>
                  </div>
                  <p className="meta">
                    Aprovar move a nota para {NOMES_DESTINO[destino] || destino}: ela passa a valer no vault e aparece em Notas e na busca.
                    Recusar guarda em <code>inbox/_recusadas</code>, fora da busca; nada é apagado.
                  </p>
                  {erro && <p className="aviso">{erro}</p>}
                </div>
              )}
            </Leitor>
          </>
        }
      />
    );
  }
  return <section><Titulo>Caixa de entrada</Titulo>{corpo}</section>;
}
