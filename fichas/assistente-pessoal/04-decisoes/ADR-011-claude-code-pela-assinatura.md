---
id: ADR-011
status: aceito
data: 2026-12-04
---
# Sessões do Claude Code pela assinatura, num contêiner isolado

## Contexto

O objetivo é aprender a montar swarms de agentes usando só recursos grátis. O Agent SDK foi descartado
porque chama a API e cobra por token. A assinatura do mantenedor já está paga e já recebe os dados
pessoais dele (ADR-009), então ela é o único recurso sem custo extra que serve para rodar agentes de
código.

## Decisão

O mantenedor usa o Claude Code pela própria assinatura, em modo `claude -p` (sem tela), dentro de um
contêiner isolado. O login vem de um token de um ano gerado com `claude setup-token` e entregue como
`CLAUDE_CODE_OAUTH_TOKEN`.

Isso é uma exceção à regra "provedor pago só com retenção zero". A regra continua valendo para toda
chave de API e para os provedores da cadeia do perfil.

Limites:
- uma sessão por vez;
- só projetos pessoais, nunca código de empresa;
- o token fica só no lançador, nunca na imagem nem no repositório;
- sem `ANTHROPIC_API_KEY` no contêiner: com a chave presente, o `-p` passa a usar a chave e cobra por
  token em vez de usar a assinatura. Também não se usa `--bare`, que ignora o token.

## Opções consideradas

- Agent SDK com chave de API: cobra por token e foge do objetivo de custo zero.
- Terminal no navegador: dá uma sessão interativa, mas não deixa o orquestrador lançar sessões sozinho.

## Consequências

- O conteúdo das sessões vai à Anthropic pela assinatura, com a retenção dela.
- Uma sessão por vez limita o paralelismo do swarm ao que a assinatura aguenta.
- O token vale um ano; depois disso é preciso gerar outro.

## Risco aceito

Os termos da assinatura não tratam com clareza de automação pessoal com `-p`. A documentação do Agent SDK
veda a terceiros oferecer o login do claude.ai em seus produtos; este uso é pessoal e não oferece login a
ninguém, mas a documentação não o cobre expressamente. O mantenedor aceita o risco e confere os termos do
consumidor antes de levar o lançador à VPS. Se os termos vedarem o uso, esta decisão cai.
