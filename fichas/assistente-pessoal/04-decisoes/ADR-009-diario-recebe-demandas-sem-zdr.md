---
id: ADR-009
status: aceito
data: 2026-12-04
---
# O Diário pode ver demandas e dados pessoais mesmo sem ZDR

## Contexto

O desenho da autonomia (03/12) proibia mandar conteúdo de demanda a um agente numa assinatura sem retenção
zero (ZDR) e deixava o Diário, o agente padrão da ponte, só com notas. Com isso o chat sem prefixo ficou
pobre: não abre demanda, não diz o estado dela e não ajuda no dia a dia. O Diário roda no Haiku da
Anthropic pela assinatura do mantenedor, que já recebe os dados pessoais dele.

## Decisão

O mantenedor aceita, em 04/12, que o Diário receba conteúdo de demanda e dados pessoais pela assinatura,
sem ZDR. O Diário pode usar `abrir_demanda` e `estado_demanda` do MCP `cerebro` e ganhar outras
ferramentas, desde que nenhuma seja irreversível.

A exigência de ZDR continua para:
- os provedores pagos chamados pelo próprio sistema (cadeia do perfil);
- o juiz de REVIEW e o produtor de código da Fase 0;
- o orquestrador, que continua mandando as fases só aos donos de `HUGGSOS_DONOS`.

## Opções consideradas

- Manter o Diário só com notas até a Fase 0: o chat padrão continuaria pobre sem data para mudar.
- Trocar o agente padrão por um com o modelo local: conversa e uso de ferramentas piores com 3B.

## Consequências

- Demandas e dados pessoais citados no Telegram vão à Anthropic pela assinatura, com a retenção dela.
- Vale só para esta instância pessoal (ADR-001); dados de terceiros (como os projetos da colaboradora)
  seguem o mesmo caminho quando passarem pelo Diário.
- Se a assinatura mudar de termos, ou se o Diário passar a ver dados de terceiros que não aceitem isso,
  esta decisão volta a ser discutida.
- Em 04/12 o Diário foi renomeado para Huggs Central no OpenBot; o relay não depende do nome.
