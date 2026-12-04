import { test } from "node:test";
import assert from "node:assert/strict";
import { menuDo, telaDoCaminho } from "../src/rotas.ts";

test("o link de confirmação que o Telegram recebe resolve para a tela Confirmar", () => {
  // formato emitido por core/despachante.py: <base>/confirmar/<código>
  const codigo = "abcdefghij0123456789_-ABCD";
  assert.deepEqual(telaDoCaminho(`/confirmar/${codigo}`), { tela: "confirmar", codigo });
  assert.deepEqual(telaDoCaminho(`/confirmar/${codigo}/`), { tela: "confirmar", codigo });
  assert.equal(telaDoCaminho("/confirmar/curto").tela, "desconhecida");
});

test("rotas do painel resolvem para a tela e carregam o parâmetro", () => {
  assert.deepEqual(telaDoCaminho("/"), { tela: "inicio" });
  assert.deepEqual(telaDoCaminho("/projetos/loja-exemplo"), { tela: "projeto", slug: "loja-exemplo" });
  assert.deepEqual(telaDoCaminho("/chamados/7"), { tela: "chamado", id: "7" });
  assert.equal(telaDoCaminho("/nada").tela, "desconhecida");
});

test("colaboradora não vê Caixa, Notas, Busca, Custo, Atuando nem Execuções", () => {
  const rotulos = menuDo("colaboradora").map((i) => i.rotulo);
  for (const proibido of ["Caixa", "Notas", "Busca", "Custo", "Atuando", "Execuções"]) {
    assert.ok(!rotulos.includes(proibido), proibido);
  }
  for (const permitido of ["Projetos", "Demandas", "Chamados", "Artefatos"]) {
    assert.ok(rotulos.includes(permitido), permitido);
  }
});

test("mantenedor vê todo o menu", () => {
  const rotulos = menuDo("mantenedor").map((i) => i.rotulo);
  for (const r of ["Caixa", "Notas", "Busca", "Custo", "Atuando", "Execuções", "Projetos"]) assert.ok(rotulos.includes(r), r);
});
