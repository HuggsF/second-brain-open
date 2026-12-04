# Fatia 1: eventos e confirmação por link — plano de implementação

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Uma triagem gravada à mão gera um evento, o despachante manda um WhatsApp ao mantenedor com um link de uso único, e o link abre no painel uma página que aprova a triagem e leva a demanda de Entrada para Spike.

**Architecture:** Duas tabelas novas no banco de demandas (`eventos` e `confirmacoes`), um despachante que lê eventos a partir da sua posição e envia pela Evolution API em loopback, e uma rota pública do painel (`/confirmar/<codigo>`) que só o mantenedor alcança. Nenhum agente participa nesta fatia.

**Tech Stack:** Python 3 (sqlite3, httpx, Starlette, click), React 19 + Vite, systemd, Evolution API em Docker na VPS.

**Spec:** `docs/superpowers/specs/2026-12-02-fluxo-automatico-de-demandas-design.md` (seções 6, 7 passos 1–4, 8, 11 item 1).

## Global Constraints

- Português no código novo, nas mensagens e nos commits (Conventional Commits, um assunto por commit).
- TDD no backend: teste antes, suíte inteira verde a cada commit (`python -m pytest -q`, `cd painel && npm test`, `npm run build`).
- Nada escuta em `0.0.0.0`. A Evolution publica a porta só em `127.0.0.1`.
- Nenhum valor de credencial em arquivo do repositório, commit, log ou resposta; só o nome da variável.
- Evento nunca guarda conteúdo da demanda: só ids, tipos, nomes de artefato e tamanhos.
- Destinatário único: o número vem de `HUGGSOS_WHATSAPP_MANTENEDOR`; texto só dos modelos fixos de `core/avisos.py`.
- Exemplos de teste fictícios; nenhuma demanda pessoal no repositório.
- Push só em `feat/projetos-huggsos`.

## Review Focus

1. Link aberto duas vezes, ou depois de respondido: a segunda resposta é recusada (410) e nada muda na demanda.
2. Link expirado (48 h): recusa com 410 e a página diz que o link venceu, sem mostrar a demanda.
3. Triagem trocada depois do link enviado (gravada de novo à mão): o link antigo não aprova a triagem nova (409).
4. Evolution fora do ar: o despachante não avança a posição do evento, tenta de novo no ciclo seguinte e não manda duas mensagens quando volta.
5. Código adivinhado ou com caracteres estranhos (`..`, vazio, 500 caracteres): 404 sem consultar outra tabela.

---

## Arquivos

| Arquivo | Responsabilidade |
|---|---|
| `core/eventos.py` (novo) | Tabela `eventos`, posição por consumidor |
| `core/confirmacoes.py` (novo) | Tabela `confirmacoes`, código de uso único |
| `core/avisos.py` (novo) | Modelos fixos de mensagem e envio pela Evolution |
| `core/despachante.py` (novo) | Reage a eventos: pede confirmação e manda o aviso |
| `core/triagem.py` | Ganha `aprovar_triagem`, usada pela CLI e pelo painel |
| `cli.py` | `demanda triar` grava evento; comando `despachante` |
| `backend/painel_api.py` | Rotas `/api/confirmacoes/{codigo}` |
| `painel/src/Confirmar.jsx`, `painel/src/main.jsx` | Página de confirmação |
| `fichas/assistente-pessoal/04-decisoes/ADR-006-*.md` | Mensagem de confirmação para o mantenedor |
| `infra/evolution/compose.yaml` (novo) | Evolution em loopback na VPS |
| `scripts/atualizar-painel.sh` | Unit do despachante e variáveis |

---

### Task 1: Registro de eventos

**Files:**
- Create: `core/eventos.py`
- Test: `tests/test_eventos.py`

**Interfaces:**
- Produces:
  - `@dataclass Evento(id: int, demanda: str, tipo: str, quando: str, quem: str, dados: dict)`
  - `class Eventos: __init__(db_path: Path)`, `registrar(demanda: str, tipo: str, quem: str, dados: dict | None = None, agora: datetime | None = None) -> int`, `pendentes(consumidor: str, limite: int = 100) -> list[Evento]`, `confirmar_ate(consumidor: str, evento_id: int) -> None`
  - `DADOS_PERMITIDOS = frozenset({"artefato", "fase_de", "fase_para", "resposta", "tipo_confirmacao", "evento_origem", "bytes"})`
- Tabelas no mesmo arquivo do banco de demandas: `eventos(id INTEGER PRIMARY KEY AUTOINCREMENT, demanda TEXT NOT NULL, tipo TEXT NOT NULL, quando TEXT NOT NULL, quem TEXT NOT NULL, dados TEXT NOT NULL DEFAULT '{}')` e `posicoes(consumidor TEXT PRIMARY KEY, evento_id INTEGER NOT NULL)`.

- [ ] **Step 1: Write the failing tests**

```python
def test_registrar_e_ler_em_ordem(self):
    a = self.ev.registrar("DEM-001", "artefato.entregue", "cli", {"artefato": "triagem"})
    b = self.ev.registrar("DEM-001", "fase.mudou", "painel:hugo", {"fase_de": "intake", "fase_para": "spike"})
    self.assertEqual([e.id for e in self.ev.pendentes("despachante")], [a, b])

def test_posicao_por_consumidor(self):
    a = self.ev.registrar("DEM-001", "x.y", "cli")
    self.ev.confirmar_ate("despachante", a)
    self.assertEqual(self.ev.pendentes("despachante"), [])
    self.assertEqual(len(self.ev.pendentes("outro")), 1)

def test_dados_fora_da_lista_sao_recusados(self):
    with self.assertRaises(ValueError):
        self.ev.registrar("DEM-001", "x.y", "cli", {"titulo": "texto da demanda"})

def test_posicao_nao_volta(self):
    a = self.ev.registrar("DEM-001", "x.y", "cli"); b = self.ev.registrar("DEM-001", "x.y", "cli")
    self.ev.confirmar_ate("d", b); self.ev.confirmar_ate("d", a)
    self.assertEqual(self.ev.pendentes("d"), [])
```

- [ ] **Step 2: Run** `python -m pytest tests/test_eventos.py -q` — Expected: FAIL (`ModuleNotFoundError: core.eventos`).
- [ ] **Step 3: Implement `core/eventos.py`.** `confirmar_ate` grava `max(atual, evento_id)`. Conexão em WAL, como `DemandLifecycleService._connect`.
- [ ] **Step 4: Run** the same command — Expected: PASS.
- [ ] **Step 5: Commit** `feat(eventos): registro de eventos da demanda com posição por consumidor`

---

### Task 2: Confirmação de uso único

**Files:**
- Create: `core/confirmacoes.py`
- Test: `tests/test_confirmacoes.py`

**Interfaces:**
- Produces:
  - `VALIDADE = timedelta(hours=48)`
  - `@dataclass Confirmacao(demanda: str, tipo: str, evento_id: int, versao: str, criada: str, expira: str, respondida_em: str | None, resposta: str | None, motivo: str)`
  - `class CodigoInvalido(Exception)`, `class CodigoVencido(Exception)` (expirado ou já usado)
  - `class Confirmacoes: __init__(db_path: Path)`, `pedir(demanda: str, tipo: str, evento_id: int, versao: str, agora: datetime) -> str` (devolve o código em claro), `abrir(codigo: str, agora: datetime) -> Confirmacao`, `responder(codigo: str, resposta: str, motivo: str, agora: datetime) -> Confirmacao`
- `versao` é o sha256 do JSON canônico da triagem no momento do pedido (`json.dumps(triagem, sort_keys=True)`); serve para o Review Focus 3.
- Tabela `confirmacoes(codigo_hash TEXT PRIMARY KEY, demanda, tipo, evento_id, versao, criada, expira, respondida_em, resposta, motivo)`. Só o sha256 do código é gravado. Código: `secrets.token_urlsafe(32)`. Código aceito só se casar `^[A-Za-z0-9_-]{20,64}$`; fora disso, `CodigoInvalido` sem consultar o banco.
- `resposta` ∈ `{"aprovada", "devolvida"}`; `devolvida` exige motivo não vazio (`ValueError`). `responder` marca a linha em uma única instrução `UPDATE ... WHERE codigo_hash=? AND respondida_em IS NULL AND expira > ?` e confere `rowcount == 1`; senão `CodigoVencido`.

- [ ] **Step 1: Write the failing tests:** `test_pedir_e_abrir`, `test_codigo_guardado_so_como_hash` (o código em claro não aparece em nenhuma linha do banco), `test_segunda_resposta_e_recusada`, `test_expirado_e_recusado` (agora + 48 h + 1 s), `test_codigo_malformado_e_invalido` (`""`, `"../x"`, `"a"*500`), `test_devolver_exige_motivo`.
- [ ] **Step 2: Run** `python -m pytest tests/test_confirmacoes.py -q` — Expected: FAIL.
- [ ] **Step 3: Implement `core/confirmacoes.py`.**
- [ ] **Step 4: Run** — Expected: PASS.
- [ ] **Step 5: Commit** `feat(confirmacoes): código de uso único com validade para confirmar pelo link`

---

### Task 3: Aprovação da triagem num lugar só, e evento na gravação

**Files:**
- Modify: `core/triagem.py` (nova função), `cli.py` (`demanda_triar`)
- Test: `tests/test_triagem.py`, `tests/test_demanda_cli.py`

**Interfaces:**
- Produces: `aprovar_triagem(atual: dict, trilha: str, por: str, agora: datetime, produtos) -> tuple[dict, list[str]]` em `core/triagem.py`: devolve a triagem aprovada e os erros (`erros_triagem`). É o bloco `else` de `demanda_triar` movido para cá, sem mudança de regra.
- Consumes: `Eventos.registrar` (Task 1).
- `demanda triar --arquivo` (triagem pendente) registra `artefato.entregue` com `{"artefato": "triagem"}`, `quem="cli"`, no banco `settings.demands_db`. `--aprovar-por` registra `confirmacao.respondida` com `{"tipo_confirmacao": "triagem", "resposta": "aprovada"}`.

- [ ] **Step 1: Write the failing tests:** `test_aprovar_triagem_preenche_trilha_e_aprovador` (função pura), `test_triar_com_arquivo_registra_evento` (CLI: depois do comando, `Eventos(...).pendentes("teste")` tem um `artefato.entregue` com `dados == {"artefato": "triagem"}`).
- [ ] **Step 2: Run** `python -m pytest tests/test_demanda_cli.py -q -k triagem` — Expected: FAIL.
- [ ] **Step 3: Implement.** `demanda_triar` chama `aprovar_triagem`; o resto do comando fica igual.
- [ ] **Step 4: Run** `python -m pytest tests/test_demanda_cli.py -q` — Expected: PASS (todos, inclusive os antigos).
- [ ] **Step 5: Commit** `feat(triagem): aprovação reutilizável e evento quando a triagem é gravada`

---

### Task 4: Aviso pela Evolution API

**Files:**
- Create: `core/avisos.py`
- Test: `tests/test_avisos.py`

**Interfaces:**
- Produces:
  - `MODELOS = {"triagem": "{id} · {titulo}: triagem pronta, trilha sugerida {trilha}. Abrir: {link}"}`
  - `texto_do_aviso(tipo: str, id: str, titulo: str, trilha: str, link: str) -> str` (título cortado em 80 caracteres; trilha vazia vira "a escolher")
  - `class AvisoFalhou(Exception)`
  - `enviar(texto: str, cliente: httpx.Client | None = None) -> None`: `POST {EVOLUTION_URL}/message/sendText/{EVOLUTION_INSTANCIA}` com JSON `{"number": HUGGSOS_WHATSAPP_MANTENEDOR, "text": texto}` e cabeçalho `apikey` lido do arquivo em `EVOLUTION_CHAVE_ARQUIVO`. Timeout 10 s.
- Recusas (`AvisoFalhou`, antes de qualquer requisição): variável ausente; `EVOLUTION_URL` com host diferente de `127.0.0.1`, `localhost` ou `[::1]`; resposta HTTP fora de 2xx. A mensagem de erro nunca contém a chave nem o número.

- [ ] **Step 1: Write the failing tests** com `httpx.MockTransport`: `test_envia_para_o_numero_da_variavel`, `test_recusa_url_fora_do_loopback` (`http://10.0.0.5:8080` → nenhuma requisição feita), `test_erro_http_vira_aviso_falhou`, `test_erro_nao_expoe_chave` (a chave do arquivo fictício não aparece em `str(exc)`), `test_texto_do_aviso_triagem`.
- [ ] **Step 2: Run** `python -m pytest tests/test_avisos.py -q` — Expected: FAIL.
- [ ] **Step 3: Implement `core/avisos.py`.**
- [ ] **Step 4: Run** — Expected: PASS.
- [ ] **Step 5: Commit** `feat(avisos): mensagem fixa ao mantenedor pela Evolution em loopback`

---

### Task 5: Despachante

**Files:**
- Create: `core/despachante.py`
- Modify: `cli.py` (comando `despachante`)
- Test: `tests/test_despachante.py`

**Interfaces:**
- Consumes: `Eventos`, `Confirmacoes`, `texto_do_aviso`, `enviar`, `AvisoFalhou`, `DemandLifecycleService`.
- Produces: `processar(svc, eventos: Eventos, confirmacoes: Confirmacoes, enviar_aviso: Callable[[str], None], link_base: str, agora: datetime) -> int` (quantos eventos tratou); comando `cli.py despachante [--uma-vez] [--intervalo 15]`, com `link_base` de `HUGGSOS_LINK_BASE` (ex.: `https://os.huggs.tech`).
- Regra: consumidor `"despachante"`. Para `artefato.entregue` com `artefato == "triagem"` e triagem ainda sem `aprovada_por`: `pedir(...)` com `versao` da triagem, registra `confirmacao.pedida` (`{"tipo_confirmacao": "triagem", "evento_origem": <id>}`), envia `texto_do_aviso` com `link = f"{link_base}/confirmar/{codigo}"`. Outros eventos: só avança a posição. Se `enviar_aviso` levantar `AvisoFalhou`, para ali **sem** avançar a posição e **sem** deixar confirmação pendente sem aviso (a confirmação e o evento são gravados só depois do envio dar certo).

- [ ] **Step 1: Write the failing tests:** `test_triagem_pendente_gera_um_aviso`, `test_triagem_ja_aprovada_nao_gera_aviso`, `test_falha_no_envio_nao_avanca_e_nao_duplica` (primeiro ciclo falha, segundo envia; total de envios bem-sucedidos = 1 e uma única confirmação no banco), `test_link_tem_o_codigo_que_abre_a_confirmacao`.
- [ ] **Step 2: Run** `python -m pytest tests/test_despachante.py -q` — Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** — Expected: PASS.
- [ ] **Step 5: Commit** `feat(despachante): pede confirmação da triagem e avisa o mantenedor`

---

### Task 6: Rotas de confirmação no painel

**Files:**
- Modify: `backend/painel_api.py`
- Test: `tests/test_painel_confirmacao.py`

**Interfaces:**
- Consumes: `Confirmacoes`, `aprovar_triagem`, `Eventos`, `_caminho`/`_triagem` já existentes no painel.
- Produces:
  - `GET /api/confirmacoes/{codigo}` → 200 `{"tipo", "demanda": <_cartao>, "triagem": <artefato triagem>, "caminho": <_caminho>, "expira"}`; 404 `CodigoInvalido`; 410 `CodigoVencido`; 409 se a `versao` não bate com a triagem atual.
  - `POST /api/confirmacoes/{codigo}` JSON `{"resposta": "aprovada"|"devolvida", "trilha"?: str, "motivo"?: str}`; 415 sem JSON. Aprovada: `aprovar_triagem(..., por="mantenedor")`, grava a triagem, registra `confirmacao.respondida`, chama `transition(intake→spike, actor="painel:hugo")` e registra `fase.mudou`; devolve o detalhe da demanda. Trilha omitida = trilha sugerida no rascunho; sem nenhuma, 400. Devolvida: grava resposta e motivo na confirmação, registra o evento, não muda a demanda. Erros de portão como nas rotas de demanda (422 com `faltando`).
- A ordem é: `responder` (consome o código) só depois de validar a trilha e a versão; se `aprovar_triagem` devolver erros, o código **não** é consumido.

- [ ] **Step 1: Write the failing tests:** `test_abrir_mostra_triagem_e_caminho`, `test_aprovar_leva_para_spike_e_registra_eventos`, `test_segunda_resposta_410`, `test_vencido_410_sem_dados_da_demanda`, `test_triagem_trocada_409`, `test_codigo_desconhecido_404`, `test_devolver_exige_motivo_400`, `test_sem_json_415`.
- [ ] **Step 2: Run** `python -m pytest tests/test_painel_confirmacao.py -q` — Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `python -m pytest tests/test_painel_confirmacao.py tests/test_painel_projetos.py tests/test_painel_api.py -q` — Expected: PASS.
- [ ] **Step 5: Commit** `feat(painel): rotas para abrir e responder uma confirmação pelo link`

---

### Task 7: Página de confirmação

**Files:**
- Create: `painel/src/Confirmar.jsx`
- Modify: `painel/src/main.jsx`, `painel/src/api.js`, `painel/src/quadro.js`, `painel/src/estilo.css`
- Test: `painel/tests/quadro.test.mjs`

**Interfaces:**
- Consumes: as rotas da Task 6; `itensDoPasso`, `TRILHAS`, `NOMES_FASE` de `quadro.js`.
- Produces: `codigoDaUrl(pathname: string) -> string | null` em `quadro.js` (só `/confirmar/<código>` com o mesmo padrão da Task 2); `api.confirmacao(codigo)`, `api.responder(codigo, corpo)`.
- `main.jsx` renderiza `<Confirmar codigo=... />` quando `codigoDaUrl(location.pathname)` não é nulo, e `<App />` nos outros casos.
- A página mostra: id e título; as quatro respostas da triagem; a trilha sugerida com a explicação de `TRILHAS`; o caminho que ela vai cobrar; botões "Aprovar com esta trilha", "Trocar trilha" (seletor com as quatro), "Devolver com motivo" (campo obrigatório). Depois de responder: carimbo e o novo estado. Link vencido: "Este link já foi usado ou venceu." sem mais nada.

- [ ] **Step 1: Write the failing test:** `codigoDaUrl` aceita `/confirmar/<22+ caracteres>` e recusa `/confirmar/`, `/confirmar/../x`, `/outra/abc`.
- [ ] **Step 2: Run** `cd painel && npm test` — Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `npm test && npm run build` — Expected: PASS.
- [ ] **Step 5: Commit** `feat(painel): página de confirmação aberta pelo link do WhatsApp`

---

### Task 8: ADR, Evolution e despachante na VPS

**Files:**
- Create: `fichas/assistente-pessoal/04-decisoes/ADR-006-confirmacao-pelo-whatsapp.md`, `infra/evolution/compose.yaml`
- Modify: `scripts/atualizar-painel.sh`, `fichas/assistente-pessoal/01-visao.md` (nota no não objetivo de envio apontando o ADR-006)

**Interfaces:**
- ADR-006: contexto (não objetivo de envio, CA4), opções (WhatsApp ao próprio mantenedor com link; e-mail; só o painel), decisão (opção 1, decidida pelo mantenedor em 2026-12-02), consequências (destinatário único por variável, texto fixo, link de uso único, conteúdo mínimo na mensagem). Precisa passar em `core.ficha.validar`.
- `compose.yaml`: imagem oficial da Evolution API com versão fixa, banco que ela exige, portas publicadas só em `127.0.0.1`, volumes em `/srv/huggsos/evolution`. Nenhum segredo no arquivo: as variáveis vêm de um `.env` na VPS, fora do repositório.
- `atualizar-painel.sh`: unit `huggsos-despachante.service` (usuário `cerebro`, `ExecStart=$VENV/bin/python $APP/cli.py despachante`, mesmas proteções do painel, `EnvironmentFile=/srv/huggsos/runtime/despachante.env`), e as verificações: `systemctl is-active huggsos-despachante` e `ss -ltn` sem `0.0.0.0` nas portas da Evolution.

- [ ] **Step 1:** Escrever o ADR-006 e rodar `python -c "from config import settings; from core import ficha; print([(r.slug, r.valida) for r in ficha.validar_todas(settings.fichas_dir, settings.base_dir)])"` — Expected: todas `True`.
- [ ] **Step 2:** Escrever `compose.yaml` e as mudanças do script; `bash -n scripts/atualizar-painel.sh` — Expected: sem saída.
- [ ] **Step 3: Run** a suíte inteira, `npm test` e `npm run build` — Expected: tudo verde.
- [ ] **Step 4: Commit** `docs(ficha): ADR-006 da confirmação pelo WhatsApp` e `chore(vps): Evolution em loopback e unit do despachante` (dois commits).

---

### Task 9: Prova na VPS (depende do mantenedor)

Antes: o mantenedor cria o `.env` da Evolution e o `despachante.env` (com `HUGGSOS_WHATSAPP_MANTENEDOR`, `EVOLUTION_*`, `HUGGSOS_LINK_BASE`), sobe a Evolution e pareia o WhatsApp pelo QR, e põe `os.huggs.tech` no ar com o Access. Sem isso, a prova para aqui.

- [ ] **Step 1:** Mostrar ao mantenedor a lista de comandos com `sudo` e esperar o "pode".
- [ ] **Step 2:** Rodar `sudo bash ~/atualizar-painel.sh --dist ~/painel-dist.tgz` — Expected: saída 0, `huggsos-despachante active`.
- [ ] **Step 3:** Gravar à mão a triagem pendente de uma demanda real (com os títulos que o mantenedor aprovar) — Expected: WhatsApp chega em até 30 s.
- [ ] **Step 4:** O mantenedor abre o link no celular e aprova — Expected: a demanda aparece em Spike no quadro, com `painel:hugo` no histórico; abrir o mesmo link de novo mostra "já foi usado ou venceu".
- [ ] **Step 5:** Auditoria nova na ficha `assistente-pessoal` com o resultado; commit `docs(ficha): auditoria da confirmação pelo WhatsApp`.
