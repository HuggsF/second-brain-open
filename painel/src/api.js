async function pedir(caminho, opcoes = {}) {
  const resposta = await fetch(caminho, {
    ...opcoes,
    headers: opcoes.body ? { "Content-Type": "application/json" } : undefined,
    credentials: "same-origin",
  });
  const dados = await resposta.json().catch(() => ({}));
  if (!resposta.ok) throw new Error(dados.erro || `Erro ${resposta.status}`);
  return dados;
}

export const api = {
  estado: () => pedir("/api/estado"),
  propostas: () => pedir("/api/propostas"),
  recentes: () => pedir("/api/recentes"),
  nota: (caminho) => pedir(`/api/nota?caminho=${encodeURIComponent(caminho)}`),
  busca: (q) => pedir(`/api/busca?q=${encodeURIComponent(q)}`),
  aprovar: (caminho, destino) =>
    pedir("/api/propostas/aprovar", { method: "POST", body: JSON.stringify({ caminho, destino }) }),
  recusar: (caminho) => pedir("/api/propostas/recusar", { method: "POST", body: JSON.stringify({ caminho }) }),
};
