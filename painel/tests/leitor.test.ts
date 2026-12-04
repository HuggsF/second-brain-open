import { test } from "node:test";
import assert from "node:assert/strict";
import { modoDoLeitor, formatarTamanho } from "../src/componentes/artefatos/modo.ts";

test("imagem abre em tela cheia; o resto vira cartão", () => {
  assert.equal(modoDoLeitor("image/png"), "imagem");
  assert.equal(modoDoLeitor("application/pdf"), "cartao");
  assert.equal(modoDoLeitor("text/plain"), "cartao");
});

test("tamanho legível", () => {
  assert.equal(formatarTamanho(512), "512 B");
  assert.equal(formatarTamanho(2048), "2 KB");
  assert.equal(formatarTamanho(3 * 1024 * 1024), "3.0 MB");
});
