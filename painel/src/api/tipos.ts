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
export type EstadoChamado = "aberto" | "em_andamento" | "resolvido" | "fechado";
export interface Chamado {
  id: string; fornecedor: string; titulo: string; estado: EstadoChamado; projeto: string; demanda: string;
  criado: string; atualizado: string; quem: string;
}
export interface EventoChamado { tipo: "criado" | "estado" | "comentario" | "artefato"; texto: string; quando: string; quem: string }
export interface ChamadoDetalhe extends Chamado { eventos: EventoChamado[]; artefatos: Artefato[] }
export interface Artefato { sha256: string; mime: string; tamanho: number; nome: string; criado: string; quem: string }
export type TipoDoAlvo = "chamado" | "demanda";

// Respostas de /api/custo, /api/saude, /api/atuando e /api/pendencias (backend/painel_api.py).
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
export interface Atuando {
  donos: Array<{ dono: string; execucoes_ativas: number; ultima: string }>;
  esperando: Array<{ demanda: string; motivo: string; desde: string }>;
}
export interface Pendencia { tipo: "proposta" | "execucao" | "aprovacao"; id: string; titulo: string; desde: string; link: string }
