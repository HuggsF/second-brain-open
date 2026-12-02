import { test } from "node:test";
import assert from "node:assert/strict";
import { blocos } from "../src/blocos.js";

test("títulos, parágrafos, listas e citações viram blocos", () => {
  const texto = "# Dia\n\nPrimeira linha\ncontinua.\n\n- um\n- dois\n\n> citado\n> junto\n\n## Seção";
  assert.deepEqual(blocos(texto), [
    { tipo: "titulo", nivel: 1, texto: "Dia" },
    { tipo: "paragrafo", texto: "Primeira linha continua." },
    { tipo: "lista", itens: ["um", "dois"] },
    { tipo: "citacao", texto: "citado junto" },
    { tipo: "titulo", nivel: 2, texto: "Seção" },
  ]);
});

test("HTML no texto continua texto: nada vira marcação", () => {
  const [bloco] = blocos("<img src=x onerror=alert(1)>");
  assert.equal(bloco.tipo, "paragrafo");
  assert.equal(bloco.texto, "<img src=x onerror=alert(1)>");
});

test("texto vazio não gera bloco", () => {
  assert.deepEqual(blocos("\n\n  \n"), []);
});
