---
id: ADR-006
status: substituido
data: 2026-12-02
---
# Confirmação de demanda por WhatsApp para o próprio mantenedor

> Substituído pelo ADR-007 no canal: o aviso vai pelo Telegram. O resto desta decisão continua valendo.

## Contexto

Os portões do fluxo de demandas (a triagem, por enquanto) só andam quando o mantenedor aprova no painel.
Para o fluxo correr sem ele abrir o painel a toda hora, o aviso precisa chegar no celular. A visão desta
ficha põe fora de escopo o "envio automático de qualquer coisa em nome da pessoa" e lista como armadilha
o assistente que age sozinho.

## Opções consideradas

1. **WhatsApp ao próprio mantenedor, com um link de uso único para o painel.** A mensagem só avisa; a
   decisão acontece no painel, atrás do Access.
2. **E-mail ao próprio mantenedor.** Mesmo desenho, mas o e-mail fica mais longe do celular no dia a dia.
3. **Só o painel.** Nada sai da VPS, mas o fluxo para enquanto ninguém abre a tela.

## Decisão

Opção 1, decidida pelo mantenedor em 2026-12-02. Não contraria o "fora de escopo": a mensagem vai só para
o mantenedor, nunca em nome dele para outra pessoa.

- Destinatário único, lido de `HUGGSOS_WHATSAPP_MANTENEDOR`; nenhum código aceita outro número.
- Texto só dos modelos fixos de `core/avisos.py`: id, título cortado, trilha sugerida e o link.
- O link vale uma vez e vence em 48 horas; o banco guarda só o hash do código.
- A Evolution API roda na VPS e só escuta em `127.0.0.1`; a chave fica num arquivo fora do repositório.

## Consequências

- O título da demanda passa pelo WhatsApp: título com dado sensível não deve ser escrito na demanda.
- Entrega no máximo uma vez por versão da triagem. Se a Evolution recusa a conexão, o despachante tenta de
  novo no ciclo seguinte. Se o pedido chega e a resposta se perde, ele não repete (a mensagem pode ter
  saído) e escreve no log; o mantenedor abre a demanda no painel. Gravar a mesma triagem de novo não gera
  outro aviso; uma triagem corrigida gera link novo, e o antigo deixa de aprovar.
- A triagem gerada pelo modelo (`gerar-artefatos`) ainda não registra evento; entra na próxima fatia.
- Cada novo tipo de aviso entra como modelo em `core/avisos.py`, com teste, e não como texto livre.
