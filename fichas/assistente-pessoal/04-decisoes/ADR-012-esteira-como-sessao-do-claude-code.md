---
id: ADR-012
status: proposto
data: 2026-12-04
---
# O Esteira roda como sessão do Claude Code, e o orquestrador pode mandar demanda a ele

## Contexto

O Esteira é o dono das fases SPIKE e SPEC. O desenho de autonomia (03/12) o colocava no OpenBot. Lá ele não lê o
repositório nem a VPS, e as demandas em SPIKE são sobre o próprio HuggsOS: ele teria de investigar sem ver o
código. O portão só conferia o formato, então a taxa de aprovação dele mediria formato, não qualidade, e essa taxa
é a linha de base da escada do squad.

A ADR-009 manteve a retenção zero para o que o orquestrador manda aos donos. A ADR-011 (branch das sessões) abre
a exceção para sessões do Claude Code pela assinatura, mas não diz que o orquestrador pode mandar demanda a elas.

## Decisão

O Esteira roda como sessão do Claude Code no contêiner do lançador (ADR-011), com o papel `esteira`: só leitura
no worktree da demanda, sem editar arquivo. O orquestrador manda a fase pelo lançador em vez do relay do OpenBot,
e pode mandar o conteúdo da demanda a essa sessão pela assinatura, nos limites da ADR-011.

O portão de SPIKE e de SPEC confere, com o checkout do repositório (`HUGGSOS_REPO`), cada `caminho:linha` citado.
Na SPIKE, a evidência precisa de pelo menos uma citação conferível.

A retenção zero continua para os provedores pagos chamados pelo próprio sistema, para o juiz de REVIEW e para
qualquer dono que não seja sessão do Claude Code.

## Opções consideradas

- Esteira no OpenBot, só com vault e demandas: liga antes, mas investiga sem ver o código.
- Esteira no OpenBot com leitura do repositório pelo MCP `cerebro`: o `cerebro` passaria a ler o repositório e a
  VPS, o que o desenho de squads isolou no contêiner, e a linha de base sairia de outra máquina.
- Fazer do Esteira o primeiro papel do squad: é o desenho da sessão de squads, e as duas disputariam os mesmos
  arquivos.

## Consequências

- O Esteira só liga depois do lançador provado na VPS e dos pedidos `papel`, `disparar` e `encerrar` (plano 2
  da sessão de squads).
- Esteira, chat e squad dividem a assinatura e uma sessão por vez. "Ocupado", "sem token" e "sem cota" adiam a
  fase sem contar como devolução.
- A linha de base da SPEC na escada passa a ser a taxa do Esteira-sessão, medida numa janela com as mesmas
  ferramentas que o squad terá.
- Se a ADR-011 cair (termos da assinatura), esta decisão cai junto.
