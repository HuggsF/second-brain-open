# Núcleo transacional do HuggsOS (Fase 4)

Data: 2026-12-03. Situação: aprovado pelo mantenedor ("juntar às novas" e ordem de seguir as fases sem
intervenção). Fonte: handoff do HuggsOS, seção 4, Fase 4; desenho da fatia 1
(`2026-12-02-fluxo-automatico-de-demandas-design.md`).

## Intenção

Uma execução pode cair no meio e voltar do último ponto salvo sem repetir chamada paga nem efeito externo.
O mesmo núcleo passa a carregar o que a fatia 1 fez à mão: eventos, links de confirmação e o aviso pelo
Telegram. E qualquer confirmação que o agente precisar pede ao mantenedor um toque num botão do Telegram.

## Metas

- Tabelas no banco das demandas (SQLite WAL): `eventos`, `posicoes`, `execucoes`, `transicoes`,
  `aprovacoes`, `outbox`, `reservas`. Estado e checkpoint gravados na mesma transação da transição.
- Estados da execução: `recebida`, `triada`, `em_execucao`, `aguardando_aprovacao`, `concluida`,
  `recusada`, `expirada`, `falhou`.
- Outbox: nunca chama nada dentro da transação. Cada intenção declara a entrega: `no_maximo_uma` (destino
  sem chave de idempotência, como o Telegram) ou `pelo_menos_uma` (destino que aceita a chave).
- Reserva de orçamento: reserva a estimativa antes da chamada paga, liquida pelo custo real e devolve a sobra.
- Broker: classes `PAID` (acima do limite automático escala; limite padrão 0) e `EXTERNAL_SEND` (sempre escala).
- Confirmação genérica: `cli.py confirmacao pedir "texto" [--esperar S]` grava uma aprovação do tipo `acao`, a outbox manda pelo
  Telegram uma mensagem com botão para `/confirmar/<código>`, e a página mostra o texto com Confirmar e Recusar.
  `cli.py confirmacao ver <id>` diz a resposta (com `--esperar`, `pedir` sai 0 aprovada, 1 recusada, 2 sem resposta).
- Portão: um teste derruba o processo (outro processo, `os._exit`) no meio de uma execução, e ela retoma sem
  repetir a chamada paga nem o efeito.

## Não-metas

O agente ReAct e a tela de Execuções (Fase 5); um tipo real de execução (só o fictício dos testes); botões
com callback dentro do Telegram (exigiriam webhook; o botão é só um link).

## Decisões

1. **Juntar** (mantenedor). `eventos` ganha `fonte` (padrão `huggsos`), `id_externo` e `hash`, com índice
   único em `(fonte, id_externo)` quando há id externo; `demanda` vira opcional (texto vazio). `confirmacoes`
   vira `aprovacoes` por cópia numa transação; a classe `Confirmacoes` continua com a mesma interface, e
   ganha `pedir_acao`. A migração preserva as linhas da VPS (evidência da auditoria de 02/12).
2. **O código do link nasce na entrega** (minha). A intenção da outbox guarda só o id da aprovação; o
   entregador gera o código, grava o hash na aprovação e manda. Assim o banco nunca guarda o link, como na
   fatia 1. Falha antes de sair: o hash volta a vazio e a intenção volta a pendente.
3. **Queda com chamada paga em voo** (minha). A reserva é gravada antes da chamada. Se o processo volta e
   acha a reserva aberta sem o checkpoint do passo, a chamada pode ter acontecido: a execução vai para
   `aguardando_aprovacao` com esse motivo, e nada é repetido sem o mantenedor.
4. **Queda com efeito em voo**: intenção `no_maximo_uma` achada em `entregando` vira `incerto` e não sai de
   novo; `pelo_menos_uma` volta a `pendente` e sai de novo com a mesma chave.
5. **Lease**: quem toma uma execução grava `dono` e `lease_ate`; outra instância só toma quando o lease venceu.
6. **Limite automático do PAID** vem de parâmetro de `decide` (padrão 0). A ligação com o perfil fica para a
   Fase 5, quando existir ferramenta paga.
7. Respostas da aprovação: `aprovada`, `devolvida` (com motivo, triagem) e `recusada` (sem motivo, ação).

## Arquivos

`core/nucleo/{__init__,banco,execucoes,outbox,reservas,motor}.py` (novos); `core/eventos.py`,
`core/confirmacoes.py`, `core/despachante.py`, `core/avisos.py` (botão), `core/policy/{classes,decide,verdict}.py`,
`backend/painel_api.py`, `painel/src/Confirmar.jsx`, `cli.py`; testes em `tests/test_nucleo_*.py` e os
existentes de eventos, confirmações, despachante, avisos, política e painel.

## Ordem (plano)

1. `banco.preparar` com migração (teste: banco da fatia 1 migra sem perder linha).
2. `execucoes` com transições e lease (testes de transição inválida, lease, checkpoint atômico).
3. `outbox` (no máximo uma / pelo menos uma, recuperação de `entregando`).
4. `reservas` (reservar acima do disponível recusa; liquidar devolve a sobra; registra custo).
5. `motor` e o portão de queda em subprocesso.
6. Despachante pela outbox e aviso com botão; testes da fatia 1 ajustados à nova semântica.
7. Aprovação de ação: `pedir_acao`, painel, página, CLI `confirmacao pedir`/`confirmacao ver`.
8. Broker `PAID`/`EXTERNAL_SEND`.
9. Suíte, build, revisão independente, auditoria na ficha, push da branch `feat/nucleo-transacional`.

## Depois da revisão (2026-12-03)

A revisão independente rejeitou a primeira versão. Corrigido na mesma branch: a resposta do link e a mudança da
execução gravam numa transação só; pedido vencido expira a execução parada (varredura no ciclo do despachante);
chamada paga que talvez tenha saído (queda, recusa depois de queda, erro no passo) fica `incerta` com o
estimado como custo; aprovar um envio não tira o teto de orçamento; 5xx e 2xx sem `ok` do Telegram contam como
incertos; lease de 15 minutos.

Pendências declaradas:
- O lease não é renovado durante o passo: um passo tem de acabar em 15 minutos (`shortcut:` em `execucoes.py`).
- `PAID` confia na estimativa que vem nos argumentos e não acumula gasto por janela; a Fase 5 calcula a
  estimativa do lado do agente, que é quem chama `decide`.
- `Outbox.recuperar` supõe um entregador por banco: não rodar `despachante --uma-vez` com o serviço ligado.
- `reservado()` não conta as `incerta`: o gasto incerto aparece no relatório, não no teto do dia.
