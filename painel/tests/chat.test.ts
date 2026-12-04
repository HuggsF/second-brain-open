import { test } from "node:test";
import assert from "node:assert/strict";
import { LIMITE_PERGUNTA, corpoDoPedido, conferirPergunta, mensagemDeErro, formatarCusto } from "../src/chat.ts";

test("corpo do pedido só leva demanda quando ela existe", () => {
  assert.deepEqual(corpoDoPedido("  e o prazo? ", undefined), { pergunta: "e o prazo?" });
  assert.deepEqual(corpoDoPedido("oi", ""), { pergunta: "oi" });
  assert.deepEqual(corpoDoPedido("oi", "DEM-1"), { pergunta: "oi", demanda: "DEM-1" });
});

test("429 trava o envio com a mensagem do limite diário", () => {
  assert.deepEqual(mensagemDeErro({ status: 429, message: "teto do chat atingido" }), { texto: "Limite diário do chat atingido", bloqueia: true });
});

test("400 mostra a mensagem do backend e não trava", () => {
  assert.deepEqual(mensagemDeErro({ status: 400, message: "pergunta vazia" }), { texto: "pergunta vazia", bloqueia: false });
});

test("outros erros viram mensagem genérica", () => {
  const r = mensagemDeErro({ message: "Failed to fetch" });
  assert.equal(r.bloqueia, false);
  assert.match(r.texto, /Não foi possível/);
  assert.doesNotMatch(r.texto, /fetch/);
});

test("limite de 4000 caracteres: exato passa, um a mais não; vazio é recusado", () => {
  assert.equal(LIMITE_PERGUNTA, 4000);
  assert.equal(conferirPergunta("a".repeat(4000)), null);
  assert.match(conferirPergunta("a".repeat(4001))!, /4000/);
  assert.ok(conferirPergunta("   "));
});

test("custo em dólar", () => {
  assert.equal(formatarCusto(0.00042), "US$ 0,00042");
  assert.equal(formatarCusto(0), "US$ 0,00");
});
