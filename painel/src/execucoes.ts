export const NOMES_ESTADO: Record<string, string> = {
  recebida: "Recebida",
  triada: "Na fila",
  em_execucao: "Rodando",
  aguardando_aprovacao: "Esperando seu ok",
  concluida: "Concluída",
  recusada: "Recusada",
  expirada: "Expirada",
  falhou: "Falhou",
};

// Uma linha legível por volta do agente: o que pensou, o que fez e o que viu.
export function resumoDaVolta(h: Record<string, any>) {
  const pensou = h.pensamento ? `${h.pensamento} ` : "";
  if (h.acao === "responder") return `${pensou}→ respondeu: ${h.resposta || ""}`.trim();
  const obs = h.observacao === undefined ? "esperando" : JSON.stringify(h.observacao).slice(0, 160);
  return `${pensou}→ ${h.ferramenta || "?"} ${h.argumentos || ""} ⇒ ${obs}`.trim();
}
