// Conferência do arquivo antes do POST. O servidor repete a checagem pela assinatura do conteúdo.
export const LIMITE_ENVIO = 20 * 1024 * 1024;

const TIPOS: Record<string, string[]> = {
  "image/png": [".png"], "image/jpeg": [".jpg", ".jpeg"], "image/webp": [".webp"], "application/pdf": [".pdf"],
};

export function conferirArquivo(a: { name: string; type: string; size: number }): string | null {
  const nome = a.name.toLowerCase();
  const exts = TIPOS[a.type];
  if (!exts || !exts.some((e) => nome.endsWith(e))) return "Só PNG, JPEG, WEBP e PDF são aceitos.";
  if (a.size === 0) return "O arquivo está vazio.";
  if (a.size > LIMITE_ENVIO) return "O arquivo passa de 20 MB.";
  return null;
}

// Mesmas saídas de core/fornecedores.py; o backend continua sendo quem decide.
const SAIDAS: Record<string, string[]> = {
  aberto: ["em_andamento", "fechado"], em_andamento: ["resolvido", "fechado"], resolvido: ["em_andamento", "fechado"], fechado: [],
};
export const transicoesDoChamado = (estado: string): string[] => SAIDAS[estado] ?? [];

export function filtrarArtefatos<T extends { mime: string; alvo: string }>(lista: T[], tipo: string, alvo: string): T[] {
  return lista.filter((a) =>
    (!tipo || (tipo === "pdf" ? a.mime === "application/pdf" : a.mime.startsWith("image/"))) && (!alvo || a.alvo === alvo));
}
