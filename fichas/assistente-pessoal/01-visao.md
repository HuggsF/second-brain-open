---
secao: 1
origem: Pitch do Shape Up
aplica: sim
---
# Visão de negócio

## Problema

O trabalho de manter a própria carreira e comunicação está espalhado: radar de vagas num artefato,
currículo mestre num documento, perfil de voz e banco de histórias em outros dois, posts agendados por
tarefas avulsas, mensagens no WhatsApp e no e-mail. Cada rotina guarda estado num lugar diferente, e o
contexto se perde entre uma conversa e outra. Já existe um motor (este repositório) com vault, política
central, orçamento e rastreio, mas ele não tem um rosto: não há onde conversar com assistentes que usem
essa memória e respeitem essas regras.

## Apetite

Seis semanas para as fases 0 a 3 (perfil privado, servidor MCP, painel com um assistente, primeiro
coletor). As fases 4 e 5 entram só se as anteriores passarem nos critérios de aceite.

## Solução

- O vault privado é a memória única: vagas, histórias, voz, decisões e diário viram notas.
- O HuggsOS é o painel, uma interface própria. Cada assistente é um agente com instruções e ferramentas próprias: **Huggs Central** (antes Diário)
  (decisões e notas do dia), **Vagas** (radar, triagem, currículo por vaga), **Growth** (posts, histórias,
  voz) e **Comunicação** (triagem de mensagens e rascunhos de resposta).
- Os bots leem e propõem pelo servidor MCP do cérebro, que passa pela política central e pelo orçamento.
- Os coletores alimentam uma caixa de entrada de propostas; a pessoa aprova o que vira nota.

## Armadilhas

- **Assistente que age sozinho.** Enviar mensagem, publicar post ou se candidatar é sempre ação com
  aprovação humana, pela política do núcleo e por eventos de aprovação no painel.
- **Dado da empresa na memória pessoal.** Material do empregador não entra. As histórias de trabalho
  entram já classificadas e sem nomes, como no banco de histórias.
- **Dado de terceiros.** Mensagens recebidas de outras pessoas não viram nota; só o que a pessoa escreveu.
- **Skills de registro público.** Nenhuma skill de terceiros é instalada sem leitura do código.

## Fora de escopo

- Uso por outras pessoas ou por uma empresa.
- Envio automático de qualquer coisa a terceiros em nome da pessoa. O aviso ao próprio mantenedor pelo
  Telegram e as decisões da política de autonomia sobre as demandas dele não são envio em nome dele
  (ADR-006, ADR-007, ADR-008).
- Substituir o currículo mestre, o LinkedIn ou o e-mail: o assistente lê e propõe; a fonte continua lá.
- Canal no celular, até o painel ter acesso móvel estável.
