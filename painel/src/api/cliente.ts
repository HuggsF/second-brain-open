import type { Artefato, Atuando, Chamado, ChamadoDetalhe, Custo, Eu, Pendencia, Saude, TipoDoAlvo } from "./tipos.ts";

export interface ErroDaApi extends Error { dados: Record<string, unknown>; status: number }

async function pedir<T = any>(caminho: string, opcoes: RequestInit = {}): Promise<T> {
  const json = typeof opcoes.body === "string";
  const resposta = await fetch(caminho, {
    ...opcoes,
    headers: json ? { "Content-Type": "application/json" } : undefined,
    credentials: "same-origin",
  });
  const dados = await resposta.json().catch(() => ({}));
  if (!resposta.ok) {
    const erro = new Error(dados.erro || `Erro ${resposta.status}`) as ErroDaApi;
    erro.dados = dados;
    erro.status = resposta.status;
    throw erro;
  }
  return dados as T;
}

const postar = <T = any>(caminho: string, corpo: unknown) => pedir<T>(caminho, { method: "POST", body: JSON.stringify(corpo) });
const enc = encodeURIComponent;
const demanda = (id: string) => `/api/demandas/${enc(id)}`;
const chamado = (id: string) => `/api/chamados/${enc(id)}`;

export const api = {
  eu: () => pedir<Eu>("/api/eu"),
  estado: () => pedir("/api/estado"),
  propostas: () => pedir("/api/propostas"),
  recentes: () => pedir("/api/recentes"),
  nota: (caminho: string) => pedir(`/api/nota?caminho=${enc(caminho)}`),
  busca: (q: string) => pedir(`/api/busca?q=${enc(q)}`),
  aprovar: (caminho: string, destino: string) => postar("/api/propostas/aprovar", { caminho, destino }),
  recusar: (caminho: string) => postar("/api/propostas/recusar", { caminho }),
  projetos: () => pedir("/api/projetos"),
  projeto: (slug: string) => pedir(`/api/projetos/${enc(slug)}`),
  demandas: (projeto?: string) => pedir(projeto ? `/api/demandas?projeto=${enc(projeto)}` : "/api/demandas"),
  demanda: (id: string) => pedir(demanda(id)),
  mudarFase: (id: string, fase: string, motivo?: string) => postar(`${demanda(id)}/fase`, { fase, motivo }),
  acao: (id: string, acao: string, motivo?: string) => postar(`${demanda(id)}/${acao}`, { motivo }),
  execucoes: () => pedir("/api/execucoes"),
  responderExecucao: (id: string, resposta: string, passo?: string) =>
    postar(`/api/execucoes/${enc(id)}/responder`, { resposta, passo }),
  confirmacao: (codigo: string) => pedir(`/api/confirmacoes/${enc(codigo)}`),
  responder: (codigo: string, corpo: unknown) => postar(`/api/confirmacoes/${enc(codigo)}`, corpo),
  custo: () => pedir<Custo>("/api/custo"),
  saude: () => pedir<Saude>("/api/saude"),
  atuando: () => pedir<Atuando>("/api/atuando"),
  pendencias: () => pedir<{ pendencias: Pendencia[] }>("/api/pendencias"),
  chat: (pergunta: string, demanda?: string) => postar("/api/chat", { pergunta, demanda }),
  chamados: () => pedir<{ chamados: Chamado[] }>("/api/chamados"),
  fornecedores: () => pedir<{ fornecedores: string[] }>("/api/fornecedores"),
  chamado: (id: string) => pedir<ChamadoDetalhe>(chamado(id)),
  criarChamado: (titulo: string, projeto = "") => postar<Chamado>("/api/chamados", { titulo, projeto }),
  estadoChamado: (id: string, estado: string) => postar<Chamado>(`${chamado(id)}/estado`, { estado }),
  comentar: (id: string, texto: string) => postar(`${chamado(id)}/comentario`, { texto }),
  ingerir: (id: string) => postar<Chamado>(`${chamado(id)}/ingerir`, {}),
  artefatos: (tipo: TipoDoAlvo, alvo: string) => pedir<{ artefatos: Artefato[] }>(`/api/artefatos?tipo=${enc(tipo)}&alvo=${enc(alvo)}`),
  // multipart: o navegador define o Content-Type com o limite; o servidor confere o tipo pela assinatura
  enviarArtefato: (arquivo: File, tipo: TipoDoAlvo, alvo: string) => {
    const form = new FormData();
    form.set("arquivo", arquivo);
    form.set("tipo", tipo);
    form.set("alvo", alvo);
    return pedir<Artefato>("/api/artefatos", { method: "POST", body: form });
  },
  urlArtefato: (sha: string) => `/api/artefatos/${enc(sha)}`,
};
