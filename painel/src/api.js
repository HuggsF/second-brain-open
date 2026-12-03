async function pedir(caminho, opcoes = {}) {
  const resposta = await fetch(caminho, {
    ...opcoes,
    headers: opcoes.body ? { "Content-Type": "application/json" } : undefined,
    credentials: "same-origin",
  });
  const dados = await resposta.json().catch(() => ({}));
  if (!resposta.ok) {
    const erro = new Error(dados.erro || `Erro ${resposta.status}`);
    erro.dados = dados;
    throw erro;
  }
  return dados;
}

const postar = (caminho, corpo) => pedir(caminho, { method: "POST", body: JSON.stringify(corpo) });
const demanda = (id) => `/api/demandas/${encodeURIComponent(id)}`;

export const api = {
  estado: () => pedir("/api/estado"),
  propostas: () => pedir("/api/propostas"),
  recentes: () => pedir("/api/recentes"),
  nota: (caminho) => pedir(`/api/nota?caminho=${encodeURIComponent(caminho)}`),
  busca: (q) => pedir(`/api/busca?q=${encodeURIComponent(q)}`),
  aprovar: (caminho, destino) => postar("/api/propostas/aprovar", { caminho, destino }),
  recusar: (caminho) => postar("/api/propostas/recusar", { caminho }),
  projetos: () => pedir("/api/projetos"),
  projeto: (slug) => pedir(`/api/projetos/${encodeURIComponent(slug)}`),
  demandas: (projeto) => pedir(`/api/demandas?projeto=${encodeURIComponent(projeto)}`),
  demanda: (id) => pedir(demanda(id)),
  mudarFase: (id, fase, motivo) => postar(`${demanda(id)}/fase`, { fase, motivo }),
  acao: (id, acao, motivo) => postar(`${demanda(id)}/${acao}`, { motivo }),
  execucoes: () => pedir("/api/execucoes"),
  responderExecucao: (id, resposta, passo) =>
    postar(`/api/execucoes/${encodeURIComponent(id)}/responder`, { resposta, passo }),
  confirmacao: (codigo) => pedir(`/api/confirmacoes/${encodeURIComponent(codigo)}`),
  responder: (codigo, corpo) => postar(`/api/confirmacoes/${encodeURIComponent(codigo)}`, corpo),
};
