import { create } from "zustand";
import { api } from "../api/cliente.ts";
import { conferirPergunta, corpoDoPedido, mensagemDeErro } from "../chat.ts";

export interface FonteDoChat { file_path: string; doc_title?: string; section?: string }
export interface MensagemDoChat {
  id: number;
  de: "voce" | "assistente";
  texto: string;
  fontes?: FonteDoChat[];
  custo?: number;
}

interface EstadoChat {
  mensagens: MensagemDoChat[];
  enviando: boolean;
  bloqueado: boolean; // teto do dia: só volta com a página recarregada
  erro: string;
  enviar: (pergunta: string, demanda?: string) => Promise<boolean>;
}

let proximo = 1;

// Só em memória: o painel é dividido por dois papéis, possivelmente no mesmo navegador.
export const useChat = create<EstadoChat>((set, get) => ({
  mensagens: [],
  enviando: false,
  bloqueado: false,
  erro: "",
  enviar: async (pergunta, demanda) => {
    const { enviando, bloqueado } = get();
    const invalida = conferirPergunta(pergunta);
    if (enviando || bloqueado || invalida) {
      if (invalida) set({ erro: invalida });
      return false;
    }
    const corpo = corpoDoPedido(pergunta, demanda);
    const minha = proximo++;
    set((s) => ({ enviando: true, erro: "", mensagens: [...s.mensagens, { id: minha, de: "voce", texto: corpo.pergunta }] }));
    try {
      const r = await api.chat(corpo.pergunta, corpo.demanda);
      set((s) => ({
        enviando: false,
        mensagens: [...s.mensagens, { id: proximo++, de: "assistente", texto: r.resposta, fontes: r.fontes ?? [], custo: r.custo_usd }],
      }));
      return true;
    } catch (e) {
      const { texto, bloqueia } = mensagemDeErro(e as { status?: number; message?: string });
      // a pergunta volta para o campo (o componente a mantém), então sai da conversa para não duplicar
      set((s) => ({ enviando: false, erro: texto, bloqueado: bloqueia, mensagens: s.mensagens.filter((m) => m.id !== minha) }));
      return false;
    }
  },
}));
