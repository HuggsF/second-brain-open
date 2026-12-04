import { useEffect, useState, type ReactNode } from "react";
import { api } from "../api/cliente.ts";
import { renderizar } from "../markdown.ts";

export const NOMES_DESTINO: Record<string, string> = {
  notas: "Notas", decisoes: "Decisões", daily: "Diário", vagas: "Vagas", historias: "Histórias", posts: "Posts",
};

export function dataCurta(iso?: string): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString("pt-BR", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" });
}

// O HTML sai sempre de renderizar(): Markdown + DOMPurify.
export function Markdown({ texto }: { texto: string }) {
  return <div className="texto-nota" dangerouslySetInnerHTML={{ __html: renderizar(texto) }} />;
}

export function Leitor({ caminho, children }: { caminho: string; children?: ReactNode }) {
  const [nota, setNota] = useState<{ caminho: string; corpo: string } | null>(null);
  const [erro, setErro] = useState("");
  useEffect(() => {
    if (!caminho) return;
    setNota(null);
    setErro("");
    api.nota(caminho).then(setNota).catch((e: Error) => setErro(e.message));
  }, [caminho]);
  if (!caminho) return null;
  if (erro) return <p className="aviso">{erro}</p>;
  if (!nota) return <p className="carregando">Abrindo a nota…</p>;
  return (
    <article className="cartao">
      <p className="meta mb-2 font-mono">{nota.caminho}</p>
      {children}
      <Markdown texto={nota.corpo} />
    </article>
  );
}

export const DuasColunas = ({ lista, mesa }: { lista: ReactNode; mesa: ReactNode }) => (
  <div className="grid gap-6 lg:grid-cols-[20rem_1fr]">
    {lista}
    <div className="relative min-w-0">{mesa}</div>
  </div>
);

// Título de tela com um filete verde por baixo.
export const Titulo = ({ children }: { children: ReactNode }) => (
  <div className="mb-6">
    <h1 className="font-titulo text-3xl font-extrabold tracking-tight">{children}</h1>
    <div className="mt-2 h-0.5 w-40 bg-gradient-to-r from-vivo/40 to-transparent" aria-hidden="true" />
  </div>
);
