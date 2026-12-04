import { test } from "node:test";
import assert from "node:assert/strict";
import { LIMITE_ENVIO, conferirArquivo, transicoesDoChamado, filtrarArtefatos } from "../src/envio.ts";

const arq = (nome: string, type: string, size: number) => ({ name: nome, type, size });

test("aceita PNG, JPEG, WEBP e PDF", () => {
  for (const [n, t] of [["a.png", "image/png"], ["b.jpg", "image/jpeg"], ["b.jpeg", "image/jpeg"], ["c.webp", "image/webp"], ["d.pdf", "application/pdf"]]) {
    assert.equal(conferirArquivo(arq(n, t, 10)), null, n);
  }
});

test("recusa .exe antes do envio", () => {
  assert.match(conferirArquivo(arq("setup.exe", "application/x-msdownload", 10))!, /PNG, JPEG, WEBP/);
  assert.ok(conferirArquivo(arq("falso.png", "application/x-msdownload", 10)));
  assert.ok(conferirArquivo(arq("falso.exe", "image/png", 10)));
});

test("limite de 20 MiB: exato passa, um byte a mais não", () => {
  assert.equal(LIMITE_ENVIO, 20 * 1024 * 1024);
  assert.equal(conferirArquivo(arq("a.pdf", "application/pdf", LIMITE_ENVIO)), null);
  assert.match(conferirArquivo(arq("a.pdf", "application/pdf", LIMITE_ENVIO + 1))!, /20 MB/);
});

test("arquivo vazio é recusado", () => {
  assert.match(conferirArquivo(arq("a.png", "image/png", 0))!, /vazio/);
});

test("transições permitidas espelham o backend", () => {
  assert.deepEqual(transicoesDoChamado("aberto"), ["em_andamento", "fechado"]);
  assert.deepEqual(transicoesDoChamado("resolvido"), ["em_andamento", "fechado"]);
  assert.deepEqual(transicoesDoChamado("fechado"), []);
  assert.deepEqual(transicoesDoChamado("desconhecido"), []);
});

test("filtra artefatos por tipo e alvo", () => {
  const l = [
    { sha256: "1", mime: "image/png", alvo: "CH-001" },
    { sha256: "2", mime: "application/pdf", alvo: "CH-001" },
    { sha256: "3", mime: "application/pdf", alvo: "D-1" },
  ];
  assert.equal(filtrarArtefatos(l, "", "").length, 3);
  assert.deepEqual(filtrarArtefatos(l, "pdf", "").map((a) => a.sha256), ["2", "3"]);
  assert.deepEqual(filtrarArtefatos(l, "imagem", "CH-001").map((a) => a.sha256), ["1"]);
});
