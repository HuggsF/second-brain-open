---
etapa: construcao
data: 2026-12-02
veredito: ambar
criterio: "Fase 2, segunda metade: aba Projetos do HuggsOS com fichas e quadro de demandas por fase, lendo fichas e banco fora do repositório"
evidencia: backend/painel_api.py
pendencia: "Publicar na VPS com scripts/atualizar-painel.sh (exige sudo do mantenedor), carregar as demandas reais e conferir que o usuário openbot não alcança o socket do painel"
prazo: 2026-12-09
dono: mantenedor
---
# Auditoria de construção: aba Projetos do HuggsOS

A aba Projetos lista as fichas com a situação, o número de problemas e uma barra com as demandas por fase.
Ao abrir uma ficha, mostra o quadro (entrada, spike, spec, dev, revisão e feito), com as bloqueadas e as
canceladas numa faixa recolhível, e embaixo as seções, as decisões e as auditorias, em texto renderizado
como blocos, sem HTML. A mudança de fase usa os botões do detalhe do cartão; não há arrastar.

Conferido localmente, com fichas e banco num diretório temporário (`BRAIN_FICHAS_DIR` e
`BRAIN_DEMANDS_DB`, ADR-009 do second-brain-open) e dados fictícios: o portão de entrada para spike recusou
uma demanda sem triagem e a tela mostrou "triagem aprovada" como o que falta; com a triagem aprovada pelo
`cli.py`, o botão moveu a demanda para spike e o histórico registrou o ator `painel:hugo`. No celular, as
colunas rolam na horizontal. Suíte Python inteira, testes de front e build passaram.

Na VPS, a unit `huggsos-painel.service` ainda não existia e o servidor não tem Node: o script instala a
unit, aceita o front já compilado e põe as duas variáveis também no `cerebro-mcp`. O veredito fica âmbar
até a publicação e as verificações do socket rodarem lá.
