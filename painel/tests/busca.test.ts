import { test } from "node:test";
import assert from "node:assert/strict";
import { destinoDaFonte } from "../src/busca.ts";

test("nota do vault abre no leitor", () => {
  assert.deepEqual(destinoDaFonte("decisoes/2026-01-exemplo.md"), { tipo: "nota", caminho: "decisoes/2026-01-exemplo.md" });
});

test("página de ficha leva ao projeto, porque /api/nota devolve 404 para fichas/", () => {
  assert.deepEqual(destinoDaFonte("fichas/loja-exemplo/visao.md"), { tipo: "projeto", slug: "loja-exemplo" });
});

test("caminho vazio ou só 'fichas/' não vira link", () => {
  assert.deepEqual(destinoDaFonte("fichas/"), { tipo: "nenhum" });
  assert.deepEqual(destinoDaFonte(""), { tipo: "nenhum" });
});
