// Tabela única das telas: caminho, quem acessa e o item de menu. Pura, para o node testar sem o navegador.
import { codigoDaUrl } from "./quadro.ts";
import type { Papel } from "./api/tipos.ts";

export type Tela =
  | "inicio" | "caixa" | "notas" | "busca" | "projetos" | "projeto" | "demandas" | "demanda" | "atuando"
  | "custo" | "chamados" | "chamado" | "artefatos" | "execucoes" | "confirmar" | "desconhecida";

export type Icone = "inicio" | "caixa" | "notas" | "busca" | "projetos" | "demandas" | "atuando" | "custo" | "chamados" | "artefatos" | "execucoes";

interface Rota { padrao: string; tela: Tela; papeis: Papel[]; menu?: { rotulo: string; icone: Icone } }

const TODOS: Papel[] = ["mantenedor", "colaboradora"];
const SO_MANTENEDOR: Papel[] = ["mantenedor"];

export const ROTAS: Rota[] = [
  { padrao: "/", tela: "inicio", papeis: TODOS, menu: { rotulo: "Início", icone: "inicio" } },
  { padrao: "/caixa", tela: "caixa", papeis: SO_MANTENEDOR, menu: { rotulo: "Caixa", icone: "caixa" } },
  { padrao: "/notas", tela: "notas", papeis: SO_MANTENEDOR, menu: { rotulo: "Notas", icone: "notas" } },
  { padrao: "/busca", tela: "busca", papeis: SO_MANTENEDOR, menu: { rotulo: "Busca", icone: "busca" } },
  { padrao: "/projetos", tela: "projetos", papeis: TODOS, menu: { rotulo: "Projetos", icone: "projetos" } },
  { padrao: "/projetos/:slug", tela: "projeto", papeis: TODOS },
  { padrao: "/demandas", tela: "demandas", papeis: TODOS, menu: { rotulo: "Demandas", icone: "demandas" } },
  { padrao: "/demandas/:id", tela: "demanda", papeis: TODOS },
  { padrao: "/atuando", tela: "atuando", papeis: SO_MANTENEDOR, menu: { rotulo: "Atuando", icone: "atuando" } },
  { padrao: "/custo", tela: "custo", papeis: SO_MANTENEDOR, menu: { rotulo: "Custo", icone: "custo" } },
  { padrao: "/chamados", tela: "chamados", papeis: TODOS, menu: { rotulo: "Chamados", icone: "chamados" } },
  { padrao: "/chamados/:id", tela: "chamado", papeis: TODOS },
  { padrao: "/artefatos", tela: "artefatos", papeis: TODOS, menu: { rotulo: "Artefatos", icone: "artefatos" } },
  { padrao: "/execucoes", tela: "execucoes", papeis: SO_MANTENEDOR, menu: { rotulo: "Execuções", icone: "execucoes" } },
];

export interface Resolvida { tela: Tela; [parametro: string]: string }

export function telaDoCaminho(caminho: string): Resolvida {
  // o link do Telegram (/confirmar/<código>) mantém o formato e a validação de quadro.ts
  const codigo = codigoDaUrl(caminho);
  if (codigo) return { tela: "confirmar", codigo };
  const partes = (caminho.replace(/\/+$/, "") || "/").split("/");
  for (const r of ROTAS) {
    const molde = r.padrao.split("/");
    if (molde.length !== partes.length) continue;
    const params: Record<string, string> = {};
    const bate = molde.every((m, i) => {
      if (!m.startsWith(":")) return m === partes[i];
      if (!partes[i]) return false;
      params[m.slice(1)] = decodeURIComponent(partes[i]);
      return true;
    });
    if (bate) return { tela: r.tela, ...params };
  }
  return { tela: "desconhecida" };
}

export const podeVer = (papel: Papel, tela: Tela): boolean =>
  tela === "confirmar" || ROTAS.some((r) => r.tela === tela && r.papeis.includes(papel));

export const menuDo = (papel: Papel) =>
  ROTAS.filter((r) => r.menu && r.papeis.includes(papel)).map((r) => ({ caminho: r.padrao, ...r.menu! }));
