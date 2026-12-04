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

