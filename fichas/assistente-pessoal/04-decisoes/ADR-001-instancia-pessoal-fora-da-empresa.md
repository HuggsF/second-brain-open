---
id: ADR-001
status: proposto
data: 2026-12-02
---
# O assistente é uma instância pessoal deste núcleo, fora de qualquer sistema de empregador

## Contexto

A pessoa mantém, no trabalho, uma base de conhecimento com painel próprio construída sobre um núcleo
parecido com este. A ideia inicial era evoluir aquele painel para assistente pessoal. Aquela base tem
escopo de empresa, e as rotinas pessoais (vagas, posts, mensagens) são dado pessoal. Misturar as duas põe
dado pessoal num repositório corporativo e dado corporativo ao alcance de um assistente pessoal.

## Opções consideradas

1. **Instância pessoal do second-brain-open, com perfil e vault privados (ADR-008 do núcleo).** Mesmo
   núcleo, nenhuma mistura; o repositório público continua genérico.
2. **Repositório privado novo, consumindo o núcleo como dependência.** Isola bem, mas cria um segundo
   lugar para manter e o núcleo ainda não é publicado como pacote.
3. **Novo perfil dentro da base da empresa.** Menor esforço, mas exige mudar o escopo daquela base e põe
   dado pessoal num repositório corporativo.

## Decisão

Opção 1, escolhida pela pessoa em 2026-12-02.

## Consequências

- O código novo (servidor MCP, caixa de entrada, coletores, variável de perfil) entra aqui, genérico.
- Perfil, vault, instruções dos bots e marcas de coleta ficam num diretório privado.
- A base da empresa não muda. Histórias de trabalho só entram no vault pessoal já classificadas e sem
  nomes de empresa, parceiros, pessoas ou números internos.
- Se um dia o núcleo for publicado como pacote, a opção 2 volta a ser avaliada.
