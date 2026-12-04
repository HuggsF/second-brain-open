// Funções puras da aba Projetos: colunas do quadro, barra de fases e textos de recusa.

export const COLUNAS = ["intake", "spike", "spec", "dev", "review", "done"];
export const FORA_DO_FLUXO = ["blocked", "cancelled"];

export const NOMES_FASE: Record<string, string> = {
  intake: "Entrada",
  spike: "Spike",
  spec: "Spec",
  dev: "Dev",
  review: "Revisão",
  done: "Feito",
  blocked: "Bloqueada",
  cancelled: "Cancelada",
};

export const NOMES_SITUACAO: Record<string, string> = {
  verde: "Verde",
  ambar: "Âmbar",
  vermelho: "Vermelho",
  "sem auditoria": "Sem auditoria",
};

// Separa o retorno de /api/demandas nas colunas do fluxo e na faixa à parte, sempre na mesma ordem.
export function montarQuadro(fases: Record<string, any[]> = {}) {
  const coluna = (fase: string) => ({ fase, nome: NOMES_FASE[fase], cartoes: fases[fase] || [] });
  return { colunas: COLUNAS.map(coluna), faixa: FORA_DO_FLUXO.map(coluna) };
}

// Segmentos da barra de uma ficha: só fases com demanda, com a fração do total.
export function barraDeFases(contagens: Record<string, number> = {}) {
  const ordem = [...COLUNAS, ...FORA_DO_FLUXO];
  const total = ordem.reduce((s, f) => s + (contagens[f] || 0), 0);
  if (!total) return { total: 0, segmentos: [] };
  return {
    total,
    segmentos: ordem
      .filter((f) => contagens[f] > 0)
      .map((f) => ({ fase: f, nome: NOMES_FASE[f], quantidade: contagens[f], fracao: contagens[f] / total })),
  };
}

export const TRILHAS: Record<string, { nome: string; explica: string }> = {
  operacional: { nome: "Operacional", explica: "rotina de manutenção; só pede uma evidência de que funcionou no fim" },
  correcao_direta: { nome: "Correção direta", explica: "conserto de bug; pede um teste que mostra o bug antes de mexer" },
  leve: { nome: "Leve", explica: "mudança pequena; pede a lista do que significa pronto" },
  completa: { nome: "Completa", explica: "coisa nova e grande; pede visão, histórias, telas e regras" },
};

// O que mostrar em cada passagem do caminho: itens com feito/falta, ou uma frase quando não há itens.
export function itensDoPasso(passo: { exige: string[] | null; falta: string[]; estado: string }) {
  if (passo.exige === null) return { frase: "definido na triagem", itens: [] };
  if (passo.estado === "passou") return { frase: passo.exige.length ? "" : "nada a cumprir", itens: passo.exige.map((t: string) => ({ texto: t, feito: true })) };
  if (!passo.exige.length && !passo.falta.length) return { frase: "nada a cumprir", itens: [] };
  const falta = new Set(passo.falta);
  const itens = passo.exige.map((t: string) => ({ texto: t, feito: !falta.has(t) }));
  // o portão pode faltar coisas além do exigido (página em proposta, por exemplo)
  for (const t of passo.falta) if (!passo.exige.includes(t)) itens.push({ texto: t, feito: false });
  return { frase: "", itens };
}

export function rotuloDias(dias: unknown) {
  const n = Math.floor(Number(dias) || 0);
  if (n < 1) return "hoje";
  return n === 1 ? "há 1 dia" : `há ${n} dias`;
}

// Texto da recusa da API na voz da interface: o que aconteceu e o que falta.
export function textoDaRecusa(erro: { dados?: Record<string, any>; message?: string } | undefined, destino: string) {
  const dados = erro?.dados || {};
  const faltando = Array.isArray(dados.faltando) ? dados.faltando : [];
  if (faltando.length) {
    return { titulo: `Para ir a ${NOMES_FASE[destino] || destino}, falta:`, itens: faltando };
  }
  return { titulo: dados.erro || erro?.message || "A mudança não foi aceita.", itens: [] };
}

// Página aberta pelo link do Telegram: /confirmar/<código>, no mesmo formato que o servidor emite.
export function codigoDaUrl(caminho: string | null | undefined) {
  const achado = /^\/confirmar\/([A-Za-z0-9_-]{20,64})\/?$/.exec(caminho || "");
  return achado ? achado[1] : null;
}

export function totalDeCartoes(fases: Record<string, any[]> = {}) {
  return Object.values(fases).reduce((s, l) => s + l.length, 0);
}

// Filtro do quadro por texto no id ou no título; texto vazio devolve o mesmo objeto.
export function filtrarFases(fases: Record<string, any[]>, texto: string) {
  const t = texto.trim().toLowerCase();
  if (!t) return fases;
  return Object.fromEntries(Object.entries(fases).map(([f, l]) => [
    f, l.filter((c) => `${c.id} ${c.titulo}`.toLowerCase().includes(t)),
  ]));
}

// O `meta` é só para mostrar: nulo não gera bloco.
export function descreverMeta(meta: any) {
  if (!meta?.origem) return null;
  const { tipo, nome, lote } = meta.origem;
  return {
    origem: `${tipo}: ${nome}${lote ? ` (lote ${lote})` : ""}`,
    rotulos: (meta.rotulos ?? []) as string[],
    conteudo: ((meta.conteudo ?? []) as any[]).map((c) => ({ modalidade: c.modalidade, ref: c.ref, legenda: c.legenda })),
  };
}

export function tamanhoLegivel(bytes: unknown) {
  const n = Number(bytes) || 0;
  if (n < 1024) return `${n} B`;
  const [v, u] = n < 1024 * 1024 ? [n / 1024, "KB"] : [n / 1024 / 1024, "MB"];
  return `${v.toFixed(1).replace(".", ",")} ${u}`;
}
