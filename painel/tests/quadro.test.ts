import { test } from "node:test";
import assert from "node:assert/strict";
import { barraDeFases, itensDoPasso, montarQuadro, rotuloDias, textoDaRecusa } from "../src/quadro.ts";

test("passo do caminho: feito, falta, nada a cumprir e definido na triagem", () => {
  assert.deepEqual(itensDoPasso({ estado: "adiante", exige: null, falta: [] }), { frase: "definido na triagem", itens: [] });
  assert.deepEqual(itensDoPasso({ estado: "adiante", exige: [], falta: [] }), { frase: "nada a cumprir", itens: [] });
  assert.deepEqual(itensDoPasso({ estado: "atual", exige: ["a", "b"], falta: ["b", "c"] }), {
    frase: "",
    itens: [{ texto: "a", feito: true }, { texto: "b", feito: false }, { texto: "c", feito: false }],
  });
  assert.deepEqual(itensDoPasso({ estado: "passou", exige: ["triagem aprovada"], falta: [] }).itens,
    [{ texto: "triagem aprovada", feito: true }]);
});

test("quadro tem as seis colunas na ordem e a faixa à parte", () => {
  const q = montarQuadro({ dev: [{ id: "DEM-002" }], blocked: [{ id: "DEM-003" }], intake: [{ id: "DEM-001" }] });
  assert.deepEqual(q.colunas.map((c) => c.fase), ["intake", "spike", "spec", "dev", "review", "done"]);
  assert.deepEqual(q.colunas[0].cartoes, [{ id: "DEM-001" }]);
  assert.deepEqual(q.colunas[1].cartoes, []);
  assert.deepEqual(q.faixa.map((c) => [c.fase, c.cartoes.length]), [["blocked", 1], ["cancelled", 0]]);
});

test("quadro sem dados não quebra", () => {
  const q = montarQuadro(undefined);
  assert.equal(q.colunas.every((c) => c.cartoes.length === 0), true);
});

test("barra mostra só as fases com demanda e soma 1", () => {
  const b = barraDeFases({ intake: 2, dev: 1, done: 0, blocked: 1 });
  assert.equal(b.total, 4);
  assert.deepEqual(b.segmentos.map((s) => s.fase), ["intake", "dev", "blocked"]);
  assert.equal(b.segmentos.reduce((s, x) => s + x.fracao, 0), 1);
  assert.deepEqual(barraDeFases({}), { total: 0, segmentos: [] });
});

test("dias na fase em texto curto", () => {
  assert.equal(rotuloDias(0.4), "hoje");
  assert.equal(rotuloDias(1.2), "há 1 dia");
  assert.equal(rotuloDias(6.9), "há 6 dias");
  assert.equal(rotuloDias(undefined), "hoje");
});

test("recusa do portão lista o que falta; outra recusa usa a mensagem da API", () => {
  const portao = textoDaRecusa({ dados: { erro: "x", faltando: ["triagem aprovada"] } }, "spike");
  assert.deepEqual(portao, { titulo: "Para ir a Spike, falta:", itens: ["triagem aprovada"] });
  const outra = textoDaRecusa({ message: "m", dados: { erro: "mudança não permitida" } }, "done");
  assert.deepEqual(outra, { titulo: "mudança não permitida", itens: [] });
});

test("código da página de confirmação só no formato emitido", async () => {
  const { codigoDaUrl } = await import("../src/quadro.ts");
  const bom = "Ab_-".repeat(10) + "xyz";
  assert.equal(codigoDaUrl(`/confirmar/${bom}`), bom);
  assert.equal(codigoDaUrl(`/confirmar/${bom}/`), bom);
  for (const ruim of ["/confirmar/", "/confirmar/../x", "/confirmar/curto", "/outra/" + bom, "/", `/confirmar/${"a".repeat(65)}`]) {
    assert.equal(codigoDaUrl(ruim), null, ruim);
  }
});

test("quadro de todos os projetos: fases desconhecidas ficam de fora e contagens somam", async () => {
  const { totalDeCartoes } = await import("../src/quadro.ts");
  const fases = { intake: [{ id: "A" }], dev: [{ id: "B" }, { id: "C" }], blocked: [{ id: "D" }], estranha: [{ id: "E" }] };
  const q = montarQuadro(fases);
  assert.equal(q.colunas.concat(q.faixa).flatMap((c) => c.cartoes).length, 4);
  assert.equal(totalDeCartoes(fases), 5);
  assert.equal(totalDeCartoes(undefined), 0);
});

test("filtro do quadro por texto no id ou no título, sem perder as fases", async () => {
  const { filtrarFases } = await import("../src/quadro.ts");
  const fases = { intake: [{ id: "DEM-001", titulo: "Corrigir etiqueta" }], dev: [{ id: "DEM-002", titulo: "Relatório" }] };
  assert.deepEqual(filtrarFases(fases, "ETIQ"), { intake: fases.intake, dev: [] });
  assert.deepEqual(filtrarFases(fases, "dem-002"), { intake: [], dev: fases.dev });
  assert.equal(filtrarFases(fases, "  "), fases);
});

test("meta: nula não mostra bloco; preenchida vira origem, rótulos e conteúdo", async () => {
  const { descreverMeta } = await import("../src/quadro.ts");
  assert.equal(descreverMeta(null), null);
  assert.equal(descreverMeta(undefined), null);
  assert.deepEqual(
    descreverMeta({ origem: { tipo: "skill", nome: "triador", lote: "L1" }, conteudo: [{ modalidade: "texto", ref: "nota", mime: "text/plain", legenda: "resumo" }], rotulos: ["a"] }),
    { origem: "skill: triador (lote L1)", rotulos: ["a"], conteudo: [{ modalidade: "texto", ref: "nota", legenda: "resumo" }] },
  );
  assert.deepEqual(descreverMeta({ origem: { tipo: "pessoa", nome: "x" } }), { origem: "pessoa: x", rotulos: [], conteudo: [] });
});

test("tamanho de arquivo em texto curto", async () => {
  const { tamanhoLegivel } = await import("../src/quadro.ts");
  assert.equal(tamanhoLegivel(512), "512 B");
  assert.equal(tamanhoLegivel(2048), "2,0 KB");
  assert.equal(tamanhoLegivel(5 * 1024 * 1024), "5,0 MB");
  assert.equal(tamanhoLegivel(undefined), "0 B");
});
