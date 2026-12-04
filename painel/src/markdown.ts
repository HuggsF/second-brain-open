// Markdown de nota (pode ter vindo de um agente) -> HTML, sempre sanitizado antes de chegar ao DOM.
import { marked } from "marked";
import DOMPurify from "dompurify";

type Purificador = { sanitize: (html: string) => string };

export const criarRenderizador = (purificador: Purificador) => (texto: unknown): string =>
  purificador.sanitize(marked.parse(String(texto ?? ""), { async: false }));

export const renderizar = criarRenderizador(DOMPurify);
