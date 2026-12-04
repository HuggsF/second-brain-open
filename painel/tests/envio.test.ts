import { test } from "node:test";
import assert from "node:assert/strict";
import { LIMITE_ENVIO, conferirArquivo } from "../src/envio.ts";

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
