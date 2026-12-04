import { test } from "node:test";
import assert from "node:assert/strict";
import { nivelDaSaude, rotuloDoNivel } from "../src/saude.ts";

const ok = { servicos: [{ servico: "executor", ultimo_pulso: "x", atrasado: false }], travas_hoje: { bloqueios: 0, lentas: 0 }, pausado: false };

test("saudável, atenção e crítico, sempre com rótulo em texto", () => {
  assert.equal(nivelDaSaude(ok), "ok");
  assert.equal(nivelDaSaude({ ...ok, travas_hoje: { bloqueios: 2, lentas: 0 } }), "atencao");
  assert.equal(nivelDaSaude({ ...ok, servicos: [{ servico: "api", ultimo_pulso: "x", atrasado: true }] }), "critico");
  assert.equal(nivelDaSaude({ ...ok, pausado: true }), "critico");
  assert.equal(nivelDaSaude({ ...ok, servicos: [] }), "atencao");
  assert.equal(rotuloDoNivel("ok"), "Saudável");
  assert.equal(rotuloDoNivel("atencao"), "Atenção");
  assert.equal(rotuloDoNivel("critico"), "Crítico");
});
