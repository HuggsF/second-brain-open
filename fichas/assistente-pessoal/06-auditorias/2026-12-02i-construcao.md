---
etapa: construcao
data: 2026-12-02
veredito: ambar
criterio: "Fase 6, briefing às 7h30 com no máximo 5 itens, relatório de domingo às 20h e 80% de concordância em um mês"
evidencia: tests/test_briefing.py
pendencia: "Avaliar os briefings por um mês e rodar cli.py briefing concordancia no VPS: 80% úteis com 80% dos itens avaliados"
prazo: 2027-01-03
dono: mantenedor
---
# Auditoria de construção: briefing diário e relatório semanal

O briefing (`core/briefing.py`) só junta itens que estão nos dados, do mais urgente ao menos:
- pedidos de ok em aberto;
- execuções que falharam nas últimas 24h;
- avisos que ficaram incertos ou falharam;
- demandas bloqueadas;
- demandas paradas há dias.

Saem no máximo 5 itens. A chave `briefing:<dia em Brasília>` na outbox impede um segundo briefing no mesmo dia, venha ele do timer, de um disparo manual ou do `Persistent`. O texto do Telegram não leva a descrição do pedido nem o motivo da falha: esses ficam atrás do link e no painel.

Cada briefing com itens tem um link de avaliação, com "Útil" ou "Não era prioridade" por item. A concordância é a fração de itens úteis entre os avaliados. A CLI `briefing concordancia` também exige que pelo menos 80% dos itens enviados tenham sido avaliados, então avaliar só um briefing bom não passa no portão.

O relatório semanal sai pelo efeito `texto.telegram`, com a chave do último domingo. Um disparo atrasado para segunda continua contando como da mesma semana.

Testes:
- `tests/test_briefing.py` tem 10 testes.
- Suíte completa: 1921 testes passaram; `npm test` (13) e o build também.

Uma revisão independente rejeitou a primeira versão. Os achados foram corrigidos em `2286b04` e cobertos por teste:
- **Descrição do pedido e motivo da falha no texto do Telegram:** agora o texto diz só "uma ação" e "veja o motivo no painel".
- **Concordância sem cobertura:** a conta agora devolve os itens enviados, e a CLI exige 80% deles avaliados.
- **Chave do relatório pela semana ISO do disparo:** um atraso para segunda comia o relatório da semana seguinte. Agora a chave é o último domingo.
- **Ordem repetida ("0" e "00") contava como avaliação completa:** agora é recusada.
- **Link vencido travava o briefing:** com o despachante parado mais de 48h, o briefing agora sai sem link de avaliação.

No VPS, em 2026-12-03 (UTC):
- O mantenedor autorizou o deploy aprovando o pedido 6 pelo Telegram.
- `atualizar-painel.sh` publicou `feat/briefing` (`2286b04`) com o backup `demands-20261203T025431Z.db`. Os serviços voltaram `active`, e o openbot segue sem alcançar o socket.
- Timers instalados:
  - `huggsos-briefing.timer`: próximo disparo em 03/12 às 10:30 UTC (7h30 em Brasília);
  - `huggsos-relatorio.timer`: próximo disparo em 06/12 às 23:00 UTC (domingo, 20h em Brasília).
- `briefing enviar` rodou como `cerebro` só com as quatro variáveis do serviço de briefing. O briefing de 02/12 ("nada pedindo você hoje", sem link) foi entregue pela outbox (item 6) às 02:54:48.
- `briefing semanal` rodou duas vezes:
  - o primeiro disparo enfileirou o relatório, que foi entregue (item 7, chave `relatorio:2026-11-29`);
  - o segundo respondeu que o relatório da semana já tinha saído.

O veredito é âmbar, não verde, porque o portão de 80% de concordância é uma medida de um mês: só fica verde quando `cli.py briefing concordancia` sair 0 no VPS depois de um mês de avaliações.

Fica para depois:
- o link de avaliação não foi exercido no VPS, porque o briefing de prova não tinha itens; está provado em teste, e o das 7h30 de 03/12 é o primeiro real;
- o fuso do `OnCalendar` depende do systemd do host, e o `list-timers` acima já mostra o horário convertido certo.
