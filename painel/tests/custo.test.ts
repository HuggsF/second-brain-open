import { test } from "node:test";
import assert from "node:assert/strict";
import { serieDeCusto } from "../src/custo.ts";

test("dias sem gasto viram 0 e as pontas da janela entram", () => {
  const s = serieDeCusto([{ dia: "2026-12-01", gasto: 1.5 }, { dia: "2026-12-03", gasto: 0.25 }], "2026-12-05", 5);
  assert.deepEqual(s.map((p) => p.dia), ["2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04", "2026-12-05"]);
  assert.deepEqual(s.map((p) => p.gasto), [1.5, 0, 0.25, 0, 0]);
});

test("histórico vazio dá a janela inteira zerada; fora da janela é ignorado; dia repetido soma", () => {
  assert.deepEqual(serieDeCusto([], "2026-03-01", 3).map((p) => p.gasto), [0, 0, 0]);
  const s = serieDeCusto([{ dia: "2026-01-01", gasto: 9 }, { dia: "2026-03-01", gasto: 1 }, { dia: "2026-03-01", gasto: 2 }], "2026-03-01", 2);
  assert.deepEqual(s, [{ dia: "2026-02-28", gasto: 0 }, { dia: "2026-03-01", gasto: 3 }]);
});
