---
etapa: construcao
data: 2026-12-02
veredito: verde
criterio: "Fase 4, núcleo transacional: um teste derruba o processo no meio de uma execução e ela retoma do checkpoint sem repetir a chamada paga nem o efeito"
evidencia: tests/test_nucleo_motor.py
---
# Auditoria de construção: núcleo transacional

O banco das demandas ganhou `execucoes`, `transicoes`, `outbox` e `reservas`. A tabela `confirmacoes` da
fatia 1 virou `aprovacoes`, copiada na mesma transação em que a antiga é apagada, e `eventos` ganhou fonte,
id externo e hash. Cada execução muda de estado com a transição gravada junto. O checkpoint, a liquidação da
reserva e as intenções de efeito gravam numa transação só, e só quem tem o lease vivo grava.

Portão: `tests/test_nucleo_motor.py` roda o motor num subprocesso que sai com `os._exit` em três pontos.
Depois do checkpoint, a execução retomada conclui com a resposta guardada: uma chamada paga e uma intenção na
outbox. Entre a chamada e o checkpoint, ou antes da chamada, a execução para em `aguardando_aprovacao` sem
repetir nada. Com o ok do mantenedor, o passo roda de novo e a reserva antiga fica `incerta` pelo estimado.
Suíte inteira: 1892 testes passaram; `npm test` e o build do painel também passaram.

Uma revisão independente rejeitou a primeira versão; o que ela achou foi corrigido antes do deploy:
- a resposta do link e a execução gravavam em transações separadas;
- uma parada com pedido vencido ficava presa e travava a reserva;
- um gasto que talvez tenha acontecido sumia da conta;
- aprovar um envio também tirava o teto de orçamento;
- um 5xx do Telegram contava como "não saiu".

No VPS, em 2026-12-03 (UTC): o mantenedor autorizou o deploy aprovando a DEM-005 pelo link do Telegram às
02:18:04. `atualizar-painel.sh` fez backup do banco (`backups/demands-20261203T022713Z.db`) e trocou o código
para `feat/nucleo-transacional`. Painel, cérebro e despachante voltaram `active`. A migração manteve as duas
aprovações (DEM-004 e DEM-005). O pedido de ação 3 (`cli.py confirmacao pedir`) foi gravado às 02:27:28; a
outbox entregou o aviso com botão de link às 02:27:30, em uma tentativa; o mantenedor aprovou às 02:27:51.

Fica para depois:
- o lease não é renovado durante o passo, então um passo tem de acabar em 15 minutos;
- `PAID` ainda confia na estimativa que vem nos argumentos e não acumula gasto por janela;
- a outbox supõe um entregador por banco;
- o gasto `incerta` não entra no teto do dia;
- a resposta pelo link não grava `quem`.
