// Contrato dos dados do painel: núcleo mais o `meta` opcional (nenhuma regra do sistema lê o `meta`).
export type Papel = "mantenedor" | "colaboradora";
export interface Eu { email: string; papel: Papel }

export interface Enriquecimento {
  origem: { tipo: "skill" | "agente" | "coletor" | "fornecedor" | "pessoa"; nome: string; lote?: string };
  conteudo: Array<{ modalidade: "texto" | "imagem" | "audio" | "video" | "arquivo"; ref: string; mime: string; legenda?: string }>;
  rotulos?: string[];
}

export interface Demanda { id: string; titulo: string; fase: string; projeto: string; status: string; meta?: Enriquecimento }
export interface Nota { caminho: string; titulo: string; corpo: string; meta?: Enriquecimento }
export interface Execucao { id: string; demanda: string; etapa: string; estado: string; meta?: Enriquecimento }
export interface Chamado { id: string; fornecedor: string; titulo: string; estado: string; demanda?: string; meta?: Enriquecimento }
export interface Artefato {
  id: string; sha256: string; mime: string; tamanho: number; nome: string;
  vinculos: Array<{ tipo: "chamado" | "demanda"; id: string }>; meta?: Enriquecimento;
}
