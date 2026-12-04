// Converte o Markdown simples das notas em blocos de dados. O React mostra tudo como texto:
// nenhuma marcação de uma nota (que pode ter vindo de um agente) chega ao DOM como HTML.
export function blocos(texto: unknown) {
  const saida: any[] = [];
  let atual: any = null;
  const fechar = () => {
    if (atual) saida.push(atual);
    atual = null;
  };
  for (const bruta of String(texto ?? "").split(/\r?\n/)) {
    const linha = bruta.trimEnd();
    const titulo = /^(#{1,3})\s+(.*)$/.exec(linha);
    const item = /^\s*[-*]\s+(.*)$/.exec(linha);
    const cita = /^>\s?(.*)$/.exec(linha);
    if (!linha.trim()) { fechar(); continue; }
    if (titulo) { fechar(); saida.push({ tipo: "titulo", nivel: titulo[1].length, texto: titulo[2] }); continue; }
    if (item) {
      if (atual?.tipo !== "lista") { fechar(); atual = { tipo: "lista", itens: [] }; }
      atual.itens.push(item[1]);
      continue;
    }
    if (cita) {
      if (atual?.tipo !== "citacao") { fechar(); atual = { tipo: "citacao", texto: cita[1] }; }
      else atual.texto = `${atual.texto} ${cita[1]}`.trim();
      continue;
    }
    if (atual?.tipo !== "paragrafo") { fechar(); atual = { tipo: "paragrafo", texto: linha.trim() }; }
    else atual.texto = `${atual.texto} ${linha.trim()}`;
  }
  fechar();
  return saida;
}
