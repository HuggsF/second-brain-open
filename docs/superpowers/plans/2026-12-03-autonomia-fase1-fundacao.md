# Autonomia, Fase 1: fundação, pausa e tetos — plano de implementação

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deixar o núcleo seguro para rodar sozinho. Toda troca de fase fica registrada, um passo longo não
perde o lease, o banco espera em vez de falhar, todo gasto entra no mesmo teto, e o mantenedor para tudo com
`/pausar` no Telegram.

**Architecture:** As correções ficam no código que já existe, sem módulo novo além de `core/pausa.py`:
- `DemandLifecycleService` grava `fase.mudou` na mesma transação da mudança.
- `motor.rodar` renova o lease numa thread enquanto o passo roda, e para entre passos quando o sistema está
  pausado.
- `core/agente/servico.disponivel` passa a ler só o tracker do perfil, depois de copiar para ele o gasto das
  reservas, e aplica os tetos por demanda e por agente.
- A ponte trata `/pausar`, `/retomar` e `/estado` como comandos, sem chamar o agente.

**Tech Stack:** Python 3, SQLite WAL, pytest (unittest), Click.

**Spec:** `docs/superpowers/specs/2026-12-03-autonomia-huggsos-design.md`. Este plano cobre a seção
"Camada 0", a pausa e os tetos da meta 6. O limite de 2 demandas em andamento fica com a política (Fase 3).

## Global Constraints

- TDD: o teste falha antes, passa depois. Suíte inteira verde a cada commit:
  `/c/Users/HugoMelo/second-brain-open/.venv/Scripts/python.exe -m pytest -q`.
- Conventional Commits em português, um assunto por commit, terminando com
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Push só na branch `feat/autonomia`; merge em `main` só com ordem do mantenedor.
- Nunca o valor de uma credencial em arquivo, commit, log ou resposta.
- Eventos só guardam as chaves de `core/eventos.DADOS_PERMITIDOS`; nada de texto da demanda.
- Sudo no VPS só depois do "pode" do mantenedor pelo Telegram (`cli.py confirmacao pedir`), com o script
  mostrado antes.
- Valores novos de orçamento: `por_demanda_usd` padrão `0.50`, `por_agente_dia_usd` padrão `0.25`, ambos `>= 0`.

## Desvio do desenho (decisão do plano)

O desenho diz "`set_gancho_fase` ligado em produção". O único uso previsto do gancho é gerar o artefato da
fase (`GeradorDeArtefatos`), e isso faz chamada paga sem a política nem o orquestrador. Por isso:
- O gancho fica para a Fase 5, junto com o orquestrador.
- Nesta fase entra o que o mapa mostrou faltar: `fase.mudou` gravado em todo caminho que muda a fase.

## Review Focus

1. **Comando com sufixo ou caixa diferente.** `/pausar@NomeDoBot`, `/Pausar` e ` /pausar ` são o mesmo
   comando. Fica a cargo da Task 6.
2. **Pausa no meio de um passo.** O passo em curso termina e grava. O passo seguinte não começa. Fica a cargo
   da Task 5.
3. **Transição recusada.** Quando a transição é recusada (`InvalidTransitionError`), nenhum `fase.mudou` fica
   gravado. Fica a cargo da Task 2.
4. **Sincronização repetida do gasto.** Rodar duas vezes não conta o gasto em dobro no tracker. Fica a cargo
   da Task 4.
5. **Execução sem demanda.** Com `demanda == ""`, o teto por demanda não se aplica. O teto por agente vale
   sempre. Fica a cargo da Task 4.

---

### Task 1: `timeout` no SQLite de Eventos e Confirmações

**Files:**
- Modify: `core/eventos.py` (`Eventos._conectar`), `core/confirmacoes.py` (`Confirmacoes._conectar`, linha ~77)
- Test: `tests/test_eventos.py`, `tests/test_confirmacoes.py`

**Interfaces:**
- Produces: nada novo. As duas classes abrem a conexão com `sqlite3.connect(str(self._db), timeout=10)`,
  igual a `core/nucleo/banco.conectar`.

- [ ] **Step 1: Escrever o teste que falha, um em cada arquivo**

```python
def test_conexao_espera_o_banco_ocupado(self):
    abertas = []
    real = sqlite3.connect
    with mock.patch("core.eventos.sqlite3.connect",
                    side_effect=lambda *a, **k: abertas.append(k) or real(*a, **k)):
        self.ev.registrar("DEM-001", "fase.mudou", "cli")
    self.assertTrue(abertas)
    self.assertTrue(all(k.get("timeout") == 10 for k in abertas))
```

Em `tests/test_confirmacoes.py`, faça o mesmo patch em `core.confirmacoes.sqlite3.connect`, em torno de uma
chamada pública que abre conexão.

- [ ] **Step 2: Rodar e ver falhar.** Rode
  `... -m pytest tests/test_eventos.py tests/test_confirmacoes.py -q`. Esperado: 2 falhas com
  `AssertionError`.
- [ ] **Step 3: Passar `timeout=10` nos dois `sqlite3.connect`.** Mantenha a chamada direta a
  `sqlite3.connect`: os testes de fechamento de conexão (`test_cada_chamada_fecha_a_conexao`) fazem patch
  nela.
- [ ] **Step 4: Rodar os dois arquivos e depois a suíte inteira.** Esperado: tudo verde.
- [ ] **Step 5: Commit** — `fix(eventos): espera o banco ocupado em eventos e confirmações`

### Task 2: `fase.mudou` em todo caminho que muda a fase

**Files:**
- Modify: `core/demand_lifecycle.py`:
  - `__init__`, linha ~386: chama `banco.preparar(self._db_path)` para as tabelas do núcleo existirem;
  - antes de `conn.commit()` em `transition` (~812), `block_demand` (~920), `unblock_demand` (~1005) e
    `cancel_demand` (~1095).
- Modify: `backend/painel_api.py:568`: remove o `eventos.registrar(... "fase.mudou" ...)`, que passa a sair do
  serviço.
- Test: `tests/test_demand_lifecycle_eventos.py` (novo); conferir `tests/test_painel_confirmacao.py:68`.

**Interfaces:**
- Consumes: `core.eventos.registrar_em(c, demanda, tipo, quem, dados)`, na transação de quem chama.
- Produces: cada mudança de fase grava um evento `fase.mudou` com:
  - `quem = actor` (o ator passado ao método);
  - `dados = {"fase_de": <fase de origem>, "fase_para": <fase de destino>}`, com os valores de `Phase.value`.

  Criar a demanda não grava `fase.mudou`.

- [ ] **Step 1: Escrever os testes que falham**

```python
def _fases(db):
    c = sqlite3.connect(db)
    try:
        return [(q, json.loads(d)) for q, d in c.execute(
            "SELECT quem, dados FROM eventos WHERE tipo = 'fase.mudou' ORDER BY id")]
    finally:
        c.close()

def test_transicao_grava_fase_mudou(self):
    # demanda em INTAKE com o que a transição exige (copie o preparo de tests/test_demand_lifecycle.py)
    self.svc.transition(d.id, Phase.SPIKE, actor="cli", reason="x")
    self.assertEqual(_fases(self.db), [("cli", {"fase_de": "intake", "fase_para": "spike"})])

def test_bloquear_desbloquear_e_cancelar_gravam(self):
    ...  # block_demand -> unblock_demand -> cancel_demand
    self.assertEqual([d["fase_para"] for _, d in _fases(self.db)], ["blocked", "intake", "cancelled"])

def test_transicao_recusada_nao_grava(self):
    with self.assertRaises(InvalidTransitionError):
        self.svc.transition(d.id, Phase.DONE, actor="cli", reason="x")
    self.assertEqual(_fases(self.db), [])

def test_criar_nao_grava(self):
    self.svc.create_demand(...)
    self.assertEqual(_fases(self.db), [])
```

- [ ] **Step 2: Rodar e ver falhar.** Rode `... -m pytest tests/test_demand_lifecycle_eventos.py -q`.
  Esperado: os testes de gravação falham com a lista vazia.
- [ ] **Step 3: Gravar o evento dentro de cada transação, antes do `conn.commit()`.** Use `registrar_em(conn,
  demand_id, "fase.mudou", actor, {...})`. Depois tire o registro manual de `backend/painel_api.py:568`.
- [ ] **Step 4: Rodar o arquivo novo, `tests/test_painel_confirmacao.py`, `tests/test_briefing.py` e a
  suíte.** Esperado: tudo verde. O teste `test_painel_confirmacao.py:68` continua esperando
  `[("confirmacao.respondida", "painel:hugo"), ("fase.mudou", "painel:hugo")]`, agora com o evento vindo do
  serviço.
- [ ] **Step 5: Commit** — `fix(demandas): grava fase.mudou em toda mudança de fase`

### Task 3: lease renovado durante o passo

**Files:**
- Modify: `core/nucleo/execucoes.py`:
  - cria `Execucoes.renovar`;
  - tira o comentário `shortcut:` das linhas 39-40.
- Modify: `core/nucleo/motor.py` (`rodar`, em volta de `proximo.executar`, linha ~190).
- Test: `tests/test_nucleo_motor.py` (ou o arquivo de testes do motor que já existe).

**Interfaces:**
- Produces:
  - `Execucoes.renovar(id: int, dono: str, agora: datetime, lease: timedelta = LEASE) -> None`: estende
    `lease_ate` para `agora + lease` numa transação `BEGIN IMMEDIATE`. Levanta `LeasePerdido` se o dono for
    outro ou se o lease já venceu.
  - `motor.rodar(..., lease: timedelta = LEASE)`: parâmetro novo, só por palavra-chave, com padrão.
    Enquanto `executar` roda, uma thread daemon chama `renovar` a cada `lease / 3`. A thread para quando
    `executar` volta ou levanta. Um `LeasePerdido` na thread só a encerra: o `salvar` seguinte já recusa
    gravar.

- [ ] **Step 1: Escrever os testes que falham**

```python
def test_batida_mantem_o_lease_durante_passo_longo(self):
    lease = timedelta(seconds=0.3)
    tomou = []
    def lento(cp):
        time.sleep(1.0)  # mais de três leases
        tomou.append(Execucoes(self.db).tomar("outro", datetime.now(timezone.utc), lease=lease, id=ex.id))
        return motor.Resultado({"ok": 1})
    fim = motor.rodar(self.db, ex.id, "dono", [motor.Passo("p", lento)], 0.0,
                      agora=lambda: datetime.now(timezone.utc), lease=lease)
    self.assertEqual(tomou, [None])
    self.assertEqual(fim.estado, Estado.CONCLUIDA)

def test_renovar_recusa_outro_dono(self):
    with self.assertRaises(LeasePerdido):
        Execucoes(self.db).renovar(ex.id, "outro", AGORA)

def test_batida_para_quando_o_passo_levanta(self):
    antes = threading.active_count()
    motor.rodar(..., [motor.Passo("p", lambda cp: 1 / 0)], ..., lease=timedelta(seconds=0.3))
    time.sleep(0.2)
    self.assertEqual(threading.active_count(), antes)
```

Para o primeiro teste: a execução precisa ter sido tomada por `"dono"` com o mesmo `lease` e o relógio real.

- [ ] **Step 2: Rodar e ver falhar.** Esperado: `AttributeError: renovar` e `TypeError` no parâmetro `lease`.
- [ ] **Step 3: Implementar `renovar` e a batida em `rodar`.** Use `threading.Thread` e `threading.Event`
  (com `wait(intervalo)`), e `join` no `finally`.
- [ ] **Step 4: Rodar o arquivo do motor, `tests/test_nucleo_execucoes.py` e a suíte.** Esperado: tudo verde,
  incluindo o teste de queda do núcleo (`os._exit`).
- [ ] **Step 5: Commit** — `fix(nucleo): renova o lease enquanto o passo roda`

### Task 4: um teto só, com gasto do agente no tracker e tetos por demanda e por agente

**Files:**
- Modify: `core/budget.py`:
  - `BudgetConfig` ganha `por_demanda_usd: float = 0.50` e `por_agente_dia_usd: float = 0.25`;
  - `__post_init__` exige `>= 0` nos dois.
- Modify: `core/local_tasks/profile.py:82-87`: lê os dois do bloco `budget`, com os padrões acima.
- Modify: `core/agente/servico.py`:
  - cria `sincronizar_gasto`;
  - `disponivel` ganha os tetos e deixa de subtrair as reservas (o tracker já as tem);
  - `rodar_uma` passa `ex.demanda` e `ex.tipo`;
  - tira o comentário `shortcut:` de `disponivel`.
- Modify: `profiles/example/profile.yaml`: documenta as duas chaves no bloco `budget`.
- Test: `tests/test_agente_servico.py` (atualizar `Tracker` falso e os testes das linhas 105-131), `tests/test_budget.py`.

**Interfaces:**
- Consumes:
  - `BudgetTracker.record(cost: CostRecord, *, envelope_id, trace_id, task, sender, ts)`;
  - `BudgetTracker.usd_por_trace(trace_ids) -> dict[str, float]`;
  - `BudgetTracker.status() -> BudgetStatus`.

  Veja os campos de `CostRecord` em `core/cost.py`.
- Produces:
  - `sincronizar_gasto(db_path: Path, tracker, agora: datetime) -> int`. Lê em `reservas` as linhas com
    status `liquidada` ou `incerta` e `criada` a partir do 1º dia do mês de `agora`. Grava no tracker cada uma
    cuja `chave` ainda não esteja em `usd_por_trace`:
    - campos de rastreio: `envelope_id = trace_id = chave`, `task = "agente"`, `sender = "huggsos"`,
      `ts = criada`;
    - campos de custo: `actual_usd = paid_equivalent_usd = real`, `provider = "huggsos"`, `model = "agente"`,
      `tier = "cloud"`, tokens e ms `0`.

    Devolve quantas gravou. É idempotente.
  - `disponivel(db_path: Path, tracker, agora: datetime, demanda: str = "", tipo: str = TIPO) -> float`:
    - sem tracker, devolve `0.0`, como hoje;
    - com tracker, chama `sincronizar_gasto` e devolve
      `max(0, min(daily_remaining, monthly_remaining, teto_demanda, teto_agente))`, onde:
      - `teto_demanda = por_demanda_usd - gasto das reservas cujas execuções têm essa demanda`. Só vale com
        `demanda != ""`.
      - `teto_agente = por_agente_dia_usd - gasto de hoje das reservas cujas execuções são desse tipo`.

      O gasto soma `real` das reservas `liquidada`/`incerta`, num join `reservas.execucao_id = execucoes.id`.

    Os tetos vêm do `BudgetConfig` do tracker. Se o tracker não expõe o config, use um parâmetro novo, só por
    palavra-chave, `config: BudgetConfig`, e `rodar_uma` o passa.

- [ ] **Step 1: Escrever os testes que falham**

```python
def test_sincronizar_grava_uma_vez(self):
    # duas reservas liquidadas (0.01 e 0.02) no mês
    t = TrackerFalso(BudgetConfig())
    self.assertEqual(servico.sincronizar_gasto(self.db, t, AGORA), 2)
    self.assertEqual(servico.sincronizar_gasto(self.db, t, AGORA), 0)
    self.assertAlmostEqual(t.status().daily_spent, 0.03)

def test_disponivel_nao_desconta_em_dobro(self):
    # reserva liquidada de 0.01 hoje; daily_usd 1.0
    self.assertAlmostEqual(servico.disponivel(self.db, TrackerFalso(BudgetConfig(daily_usd=1.0)), AGORA), 0.99)

def test_teto_por_demanda(self):
    # execução da demanda DEM-1 gastou 0.45; por_demanda_usd 0.50
    self.assertAlmostEqual(servico.disponivel(self.db, t, AGORA, demanda="DEM-1"), 0.05)

def test_sem_demanda_so_vale_o_teto_do_agente(self):
    # gasto do tipo hoje 0.20; por_agente_dia_usd 0.25; diário sobrando 1.0
    self.assertAlmostEqual(servico.disponivel(self.db, t, AGORA, demanda=""), 0.05)

def test_config_recusa_teto_negativo(self):
    with self.assertRaises(ValueError):
        BudgetConfig(por_demanda_usd=-1)
```

`TrackerFalso` guarda os registros numa lista e implementa `record`, `usd_por_trace` e `status`, somando por
dia e por mês a partir do `ts`.

- [ ] **Step 2: Rodar e ver falhar.** Rode `... -m pytest tests/test_agente_servico.py tests/test_budget.py -q`.
- [ ] **Step 3: Implementar.** Ajuste os testes antigos de `disponivel` (linhas 105-131) ao novo contrato: o
  gasto chega pelo tracker, não é mais subtraído direto das reservas.
- [ ] **Step 4: Rodar os arquivos, `tests/test_local_tasks_profile*.py` e a suíte.** Esperado: tudo verde.
- [ ] **Step 5: Commit** — `feat(orcamento): um teto só, com gasto do agente e tetos por demanda e por agente`

### Task 5: interruptor de pausa

**Files:**
- Create: `core/pausa.py`
- Modify: `core/nucleo/banco.py`: entra em `_TABELAS`
  `CREATE TABLE IF NOT EXISTS interruptores (nome TEXT PRIMARY KEY, ligado INTEGER NOT NULL, quando TEXT NOT NULL, quem TEXT NOT NULL)`.
- Modify: `core/nucleo/motor.py` (`rodar`, no topo do laço) e `core/agente/servico.py` (`rodar_uma`, antes de
  `tomar`).
- Test: `tests/test_pausa.py` (novo) e o arquivo do motor.

**Interfaces:**
- Produces:
  - `pausar_em(c: sqlite3.Connection, quem: str, agora: datetime) -> bool` e
    `retomar_em(c, quem, agora) -> bool`: rodam na transação de quem chama. Devolvem `True` se mudou o estado.
    Quando mudou, gravam o evento `sistema.pausado` ou `sistema.retomado`, com `demanda = ""`, `quem` e
    `dados = {}`.
  - `pausar(db_path: Path, quem: str, agora: datetime) -> bool` e `retomar(db_path, quem, agora) -> bool`:
    abrem a própria transação.
  - `estado(db_path: Path) -> tuple[bool, str, str]`: devolve `(pausado, quando, quem)`. Quando o sistema
    nunca foi pausado, devolve `(False, "", "")`.
  - `pausado(db_path: Path) -> bool`.
  - Nome do interruptor: `"tudo"`.
  - `motor.rodar`: se `pausado(db_path)` no topo do laço, devolve a execução como está (`em_execucao`), sem
    rodar o próximo passo.
  - `servico.rodar_uma`: se pausado, devolve `None` sem tomar nada.

- [ ] **Step 1: Escrever os testes que falham**

```python
def test_pausar_e_retomar(self):
    self.assertTrue(pausa.pausar(self.db, "telegram", AGORA))
    self.assertFalse(pausa.pausar(self.db, "telegram", AGORA))  # já pausado
    self.assertEqual(pausa.estado(self.db)[0], True)
    self.assertTrue(pausa.retomar(self.db, "telegram", AGORA))
    self.assertFalse(pausa.pausado(self.db))
    self.assertEqual(tipos_de_evento(self.db), ["sistema.pausado", "sistema.retomado"])

def test_nunca_pausado(self):
    self.assertEqual(pausa.estado(self.db), (False, "", ""))

def test_motor_termina_o_passo_e_nao_comeca_o_seguinte(self):
    def primeiro(cp):
        pausa.pausar(self.db, "teste", AGORA)
        return motor.Resultado({"a": 1})
    fim = motor.rodar(self.db, ex.id, "dono", [motor.Passo("a", primeiro), motor.Passo("b", nao_pode_rodar)], 0.0)
    self.assertEqual(fim.estado, Estado.EM_EXECUCAO)
    self.assertEqual(fim.checkpoint["_feitos"], ["a"])

def test_agente_nao_toma_execucao_pausado(self):
    pausa.pausar(self.db, "teste", AGORA)
    self.assertIsNone(servico.rodar_uma(self.db, "dono", fabricar, None, agora=lambda: AGORA))
```

- [ ] **Step 2: Rodar e ver falhar.** Esperado: `ModuleNotFoundError: core.pausa`.
- [ ] **Step 3: Implementar `core/pausa.py` e as duas checagens.**
- [ ] **Step 4: Rodar os arquivos e a suíte.** Esperado: tudo verde.
- [ ] **Step 5: Commit** — `feat(pausa): interruptor que para o motor entre passos`

### Task 6: `/pausar`, `/retomar` e `/estado` pela ponte

**Files:**
- Modify: `core/ponte.py` (`processar`, no laço, antes de `relay.enviar`)
- Test: `tests/test_ponte.py`

**Interfaces:**
- Consumes: `pausa.pausar_em`, `pausa.retomar_em` e `pausa.estado` (Task 5); `outbox.enfileirar`.
- Produces:
  - **Reconhecimento.** Uma mensagem nova (estado `None`) é comando quando `_normal(texto).split("@")[0]` é
    `/pausar`, `/retomar` ou `/estado`. O comando não vai ao relay.
  - **Transação.** Numa transação só: aplica o comando, enfileira a resposta e grava
    `ponte.estado = "comando"`. A resposta vai em `EFEITO_TEXTO`, com chave `ponte:<id_externo>`,
    `"no_maximo_uma"` e `responder_a` igual à mensagem.
  - **Textos de resposta, exatos:**
    - `/pausar`: `"Pausado. Nada novo roda até /retomar."`
    - `/pausar` já pausado: `"Já estava pausado."`
    - `/retomar`: `"Retomado."`
    - `/retomar` sem pausa: `"Não estava pausado."`
    - `/estado` pausado: `"Pausado desde {quando} por {quem}."`
    - `/estado` rodando: `"Rodando."`
  - `quem` do comando é `"telegram"`. A resposta de um comando não conta como "resposta anterior" para a
    regra de repetição: ela olha só `estado = 'enviada'`.

- [ ] **Step 1: Escrever os testes que falham**

```python
def test_pausar_nao_vai_ao_agente(self):
    self._coletar("/pausar@HuggsBot")
    relay = RelayFalso()
    self.assertEqual(ponte.processar(self.db, relay, AGORA), {self.id: "comando"})
    self.assertEqual(relay.enviados, [])
    self.assertTrue(pausa.pausado(self.db))
    self.assertEqual(self._textos_na_outbox(), ["Pausado. Nada novo roda até /retomar."])

def test_comando_com_caixa_e_espacos(self):
    self._coletar("  /Retomar ")
    ponte.processar(self.db, RelayFalso(), AGORA)
    self.assertEqual(self._textos_na_outbox(), ["Não estava pausado."])

def test_estado(self):
    pausa.pausar(self.db, "telegram", AGORA)
    self._coletar("/estado")
    ponte.processar(self.db, RelayFalso(), AGORA)
    self.assertIn("Pausado desde", self._textos_na_outbox()[0])

def test_comando_nao_vira_resposta_anterior(self):
    # resposta "Retomado." do agente depois de um /retomar não é barrada como repetida
```

Use os helpers de coleta e o relay falso que `tests/test_ponte.py` já tem.

- [ ] **Step 2: Rodar e ver falhar.** Rode `... -m pytest tests/test_ponte.py -q`.
- [ ] **Step 3: Implementar.**
- [ ] **Step 4: Rodar o arquivo e a suíte.** Esperado: tudo verde.
- [ ] **Step 5: Commit** — `feat(ponte): /pausar, /retomar e /estado no Telegram`

### Task 7: publicar no VPS e provar

**Files:** nenhum código. A prova vai para `fichas/assistente-pessoal/06-auditorias/2026-12-03d-fundacao.md`.

- [ ] **Step 1: Branch e pacote do painel.** Faça push de `feat/autonomia`. Rode `npm test` e `npm run build`
  em `painel` só se `painel/src` mudou; nesta fase não muda.
- [ ] **Step 2: Pedir o "pode" do mantenedor.** Mostre os comandos do deploy e peça o "pode" pelo Telegram:
  `cli.py confirmacao pedir "Publicar feat/autonomia (fase 1) no VPS: sudo bash ~/atualizar-painel.sh --ramo feat/autonomia" --esperar 1800`.
  Siga só com a saída 0.
- [ ] **Step 3: Deploy.** Gere o script sem CRLF, copie com `scp` e rode
  `sudo -n bash ~/atualizar-painel.sh --ramo feat/autonomia --dist ~/painel-dist.tgz`.
- [ ] **Step 4: Prova no VPS.**
  1. Mande `/estado` ao bot. Esperado: "Rodando." em resposta à mensagem.
  2. Mande `/pausar`. Esperado: "Pausado…", e o evento `sistema.pausado` gravado.
  3. Rode o agente com o sistema pausado. Esperado: nada é tomado.
  4. Mande `/retomar`. Esperado: "Retomado.".
  5. Confira que nenhuma mensagem de comando foi ao relay (`ponte.estado = 'comando'`).
  6. Confira que o `budget.db` tem as reservas do agente (`task = 'agente'`).
- [ ] **Step 5: Auditoria e commit.** Escreva a auditoria (veredito, critério, evidência, tabela da prova)
  e faça o commit `docs(auditoria): fundação da autonomia no VPS`.
