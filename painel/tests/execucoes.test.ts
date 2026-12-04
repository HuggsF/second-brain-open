import { test } from "node:test";
import assert from "node:assert/strict";
import { NOMES_ESTADO, resumoDaVolta } from "../src/execucoes.ts";

test("resumo da volta que usou ferramenta", () => {
  const linha = resumoDaVolta({ pensamento: "preciso buscar", acao: "usar", ferramenta: "buscar",
    argumentos: '{"pergunta":"backup"}', observacao: { trechos: ["3h"] } });
  assert.equal(linha, 'preciso buscar → buscar {"pergunta":"backup"} ⇒ {"trechos":["3h"]}');
});

test("volta parada esperando e volta que respondeu", () => {
  assert.match(resumoDaVolta({ acao: "usar", ferramenta: "avisar", argumentos: "{}" }), /esperando$/);
  assert.equal(resumoDaVolta({ acao: "responder", resposta: "às 3h" }), "→ respondeu: às 3h");
});

test("todo estado do núcleo tem nome", () => {
  for (const e of ["recebida", "triada", "em_execucao", "aguardando_aprovacao", "concluida", "recusada", "expirada", "falhou"]) {
    assert.ok(NOMES_ESTADO[e], e);
  }
});
