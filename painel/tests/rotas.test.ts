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
  assert.deepEqual(telaDoCaminho("/"), { tela: "demandas" });
  assert.deepEqual(telaDoCaminho("/demandas"), { tela: "demandas" });
  assert.deepEqual(telaDoCaminho("/projetos/loja-exemplo"), { tela: "projeto", slug: "loja-exemplo" });
  assert.deepEqual(telaDoCaminho("/demandas/DEM-007"), { tela: "demanda", id: "DEM-007" });
  for (const fora of ["/busca", "/atuando", "/chamados", "/artefatos"]) assert.equal(telaDoCaminho(fora).tela, "desconhecida", fora);
  assert.equal(telaDoCaminho("/nada").tela, "desconhecida");
});

test("colaboradora vê só Demandas e Projetos", () => {
  assert.deepEqual(menuDo("colaboradora").map((i) => i.rotulo), ["Demandas", "Projetos"]);
});

test("mantenedor vê as seis telas, com o quadro primeiro", () => {
  assert.deepEqual(menuDo("mantenedor").map((i) => i.rotulo), ["Demandas", "Caixa", "Notas", "Projetos", "Execuções", "Custo"]);
});
