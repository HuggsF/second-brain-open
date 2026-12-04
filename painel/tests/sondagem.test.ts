import { test } from "node:test";
import assert from "node:assert/strict";
import { semSobrepor } from "../src/sondagem.ts";

test("pula a rodada enquanto a anterior não terminou", async () => {
  let chamadas = 0;
  let soltar!: () => void;
  const rodada = semSobrepor(() => { chamadas++; return new Promise<void>((r) => { soltar = r; }); });
  const a = rodada();
  await rodada();
  assert.equal(chamadas, 1);
  soltar();
  await a;
  const b = rodada();
  assert.equal(chamadas, 2);
  soltar();
  await b;
});

test("falha libera a trava e não vaza erro", async () => {
  let chamadas = 0;
  const rodada = semSobrepor(async () => { chamadas++; throw new Error("fora"); });
  await rodada();
  await rodada();
  assert.equal(chamadas, 2);
});
