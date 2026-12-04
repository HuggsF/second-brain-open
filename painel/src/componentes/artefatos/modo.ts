export function modoDoLeitor(mime: string): "imagem" | "cartao" {
  return mime.startsWith("image/") ? "imagem" : "cartao";
}

export function formatarTamanho(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}
