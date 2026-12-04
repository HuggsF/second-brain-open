import { create } from "zustand";
import { api } from "../api/cliente.ts";
import type { Eu } from "../api/tipos.ts";

interface EstadoEu { eu: Eu | null; erro: string; carregar: () => Promise<void> }

export const useEu = create<EstadoEu>((set) => ({
  eu: null,
  erro: "",
  carregar: () =>
    api.eu().then((eu) => set({ eu, erro: "" }), (e: Error) => set({ erro: e.message })),
}));
