// Contrato dos dados do painel: núcleo mais o `meta` opcional (nenhuma regra do sistema lê o `meta`).
export type Papel = "mantenedor" | "colaboradora";
export interface Eu { email: string; papel: Papel }

export interface Enriquecimento {
  origem: { tipo: "skill" | "agente" | "coletor" | "fornecedor" | "pessoa"; nome: string; lote?: string };
  conteudo: Array<{ modalidade: "texto" | "imagem" | "audio" | "video" | "arquivo"; ref: string; mime: string; legenda?: string }>;
  rotulos?: string[];
}

export interface Artefato { sha256: string; mime: string; tamanho: number; nome: string; criado: string; quem: string }
export type TipoDoAlvo = "chamado" | "demanda";

// Respostas de /api/custo, /api/saude e /api/pendencias (backend/painel_api.py).
export interface PontoDeCusto { dia: string; gasto: number }
interface Janela { gasto: number; limite: number; restante: number }
export interface Custo {
  estado: string; dia: Janela; mes: Janela;
  por_demanda: Array<{ demanda: string; gasto: number; teto: number }>;
  por_agente: Array<{ agente: string; gasto: number; teto: number }>;
  historico: PontoDeCusto[];
}
export interface Saude {
  servicos: Array<{ servico: string; ultimo_pulso: string; atrasado: boolean }>;
  travas_hoje: { bloqueios: number; lentas: number };
  pausado: boolean;
}
export interface Pendencia { tipo: "proposta" | "execucao" | "aprovacao"; id: string; titulo: string; desde: string; link: string }
