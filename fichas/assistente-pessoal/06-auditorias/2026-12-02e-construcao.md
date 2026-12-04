---
etapa: construcao
data: 2026-12-02
veredito: verde
criterio: "Fase 2, segunda metade: aba Projetos do HuggsOS com fichas e quadro de demandas por fase, lendo fichas e banco fora do repositório"
evidencia: backend/painel_api.py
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

Na VPS, `scripts/atualizar-painel.sh` instalou a unit `huggsos-painel` (que não existia), usou o front
compilado fora (o servidor não tem Node) e pôs as duas variáveis também no `cerebro-mcp`. Resultado: os dois
serviços `active`, `/api/projetos` e `/api/demandas` com 200 e JSON válido como `cerebro`, e o usuário
`openbot` recusado no socket, que fica em `/run/huggsos` com modo 0750. Quatro demandas reais entraram em
`intake` com `--projeto assistente-pessoal`, e a aba mostrou o quadro com elas pelo túnel SSH, sem porta
aberta na VPS.

O cartão de cada demanda mostra a triagem, a trilha e o caminho inteiro, com o que cada passagem exige
e o que já foi cumprido. Com a triagem de DEM-003 (Backup diário do vault) aprovada pelo mantenedor na
trilha operacional, a demanda foi movida de Entrada para Spike pela tela, e o histórico no banco da VPS
registrou `painel:hugo` com o motivo escrito.
