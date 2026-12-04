import { test } from "node:test";
import assert from "node:assert/strict";
import { contadoresDoInicio, fontesDoInicio } from "../src/inicio.ts";

const dados = {
  estado: { notas: 12, propostas: 3 },
  pendencias: [{ tipo: "proposta" }, { tipo: "execucao" }],
  projetos: [{ slug: "a" }, { slug: "b" }, { slug: "c" }],
};

test("mantenedor consulta estado, pendências e projetos", () => {
  assert.deepEqual(fontesDoInicio("mantenedor"), ["estado", "pendencias", "projetos"]);
  const c = contadoresDoInicio("mantenedor", dados);
  assert.deepEqual(c.map((x) => [x.chave, x.valor]), [["pendencias", 2], ["propostas", 3], ["notas", 12], ["projetos", 3]]);
});

test("colaboradora não consulta o estado do vault e só vê pendências e projetos", () => {
  assert.deepEqual(fontesDoInicio("colaboradora"), ["pendencias", "projetos"]);
  const c = contadoresDoInicio("colaboradora", { ...dados, estado: undefined });
  assert.deepEqual(c.map((x) => x.chave), ["pendencias", "projetos"]);
});
