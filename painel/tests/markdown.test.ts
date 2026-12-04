import { test } from "node:test";
import assert from "node:assert/strict";
import { JSDOM } from "jsdom";
import DOMPurify from "dompurify";
import { criarRenderizador } from "../src/markdown.ts";

// DOMPurify real sobre um DOM real (jsdom); nenhum dublê do sanitizador.
const renderizar = criarRenderizador(DOMPurify(new JSDOM("").window as unknown as Window & typeof globalThis));

test("renderiza o Markdown comum", () => {
  const html = renderizar("# Título\n\n- um\n- dois\n\n> citação");
  assert.match(html, /<h1[^>]*>Título<\/h1>/);
  assert.match(html, /<li>um<\/li>/);
  assert.match(html, /<blockquote>/);
});

test("remove script, manipuladores de evento e javascript: de uma nota vinda de agente", () => {
  const html = renderizar(
    'Oi <script>alert(1)</script>\n\n<img src=x onerror="alert(2)">\n\n[clique](javascript:alert(3))\n\n<a href="x" onclick="alert(4)">a</a>',
  );
  assert.doesNotMatch(html, /<script/i);
  assert.doesNotMatch(html, /onerror/i);
  assert.doesNotMatch(html, /onclick/i);
  assert.doesNotMatch(html, /javascript:/i);
  assert.match(html, /Oi/);
});
