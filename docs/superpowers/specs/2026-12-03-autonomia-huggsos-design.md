# Autonomia do HuggsOS: sentidos, descoberta, decisão e entrega

Data: 2026-12-03. Situação: proposto, espera a aprovação do mantenedor. Fontes: a conversa de 03/12 (quatro
camadas, abordagem A de agentes, digest diário no Telegram, revisão pelo padrão da poteto), o relatório
`sbo-dados/reports/Orquestração de agentes Claude e Gemini.md` e o mapa do código feito em 03/12.

## Intenção

O mantenedor quer que o ritmo "quando você puder" vá a quase zero: o sistema descobre o que melhorar, decide
o que é seguro fazer, faz e mostra o resultado, sem que ninguém tenha pedido. Ele só aprova o que é
irreversível ou sai para terceiros (merge, deploy, sudo, mensagem a outra pessoa), uma vez por dia, num
resumo no Telegram.

A qualidade não pode depender de um carimbo. Por isso o desenho segue três ideias do padrão da poteto:
- **Juiz independente.** Só conta como revisão o juiz de outro fornecedor. Checagem mecânica é código, não
  modelo.
- **Evidência que um terceiro confere.** Todo PASS traz o teste falhando antes da mudança e a métrica medida
  contra a linha de base.
- **Confiar em um agente antes de paralelizar.** Começa com um dono só, de ponta a ponta. Os outros entram um
  por vez, quando o anterior tiver uma taxa de aprovação medida.

## Metas

1. **Sentidos 24/7.** Cada serviço grava um pulso; um vigia avisa quando um pulso atrasa.
2. **Descoberta agendada.** Um timer transforma sinais (recorrência, falhas, demandas paradas, métrica abaixo
   do portão) em propostas de demanda, cada uma com origem, evidência e critério de sucesso medível, sem
   duplicar.
3. **Decisão por política.** Uma política automática aprova os portões da demanda quando todos os critérios
   abaixo valem; o resto espera o mantenedor. Toda decisão fica gravada com o motivo.
4. **Entrega por um dono só, primeiro.** O orquestrador manda cada fase de uma demanda aprovada ao agente
   dono, que a leva de ponta a ponta. Um portão em código decide se a fase passa.
5. **Medição do efeito.** Depois de DONE, o critério de sucesso é medido contra a linha de base, e o
   resultado entra no digest.
6. **Freios.** Teto diário e mensal em USD, teto por demanda e por agente, limite de 2 demandas em
   andamento, `/pausar` e `/retomar` no Telegram, no máximo 2 devoluções por fase (depois BLOCKED).
7. **Taxa de aprovação por dono.** Cada dono tem uma taxa medida: fases que passaram no portão sem
   devolução, sobre fases entregues. Ela decide quando entra o próximo dono.

## Não-metas

- Nenhuma ferramenta de agente faz merge, deploy, sudo ou push em `main`. Merge e deploy só pelo executor do
  lote, item por item, depois do "sim" do mantenedor no digest.
- Não cria agentes no OpenBot por API (a API local não cria); a criação é pela interface web.
- Não liga Claude nem Gemini pagos sem provedor com retenção zero (Fase 0, abaixo).
- Não usa o modelo local como revisor. Ele pode produzir artefatos; não julga.
- Não liga nove donos de uma vez.
- Não muda o painel além do necessário para mostrar pausa, digest, decisões da política e taxas por dono.

## Anti-metas (falharia mesmo funcionando)

- Gastar sem teto, ou o teto valer só para uma parte do gasto (hoje o agente gasta fora do rastreador).
- Abrir demanda repetida a cada volta do timer.
- O mantenedor receber mais de um resumo por dia ou ter de abrir o painel para entender o que aconteceu.
- Um passo longo perder o lease e outro processo repetir a chamada paga.
- O mantenedor aprovar sem ler: um "aprovar tudo" num lote sem evidência por item.
- Um PASS sem evidência que um terceiro possa conferir, ou um teste que nunca falhou.

## Restrições (valem todas as regras do handoff)

- Só loopback ou socket Unix; nada em 0.0.0.0; nada no ufw, no firewall da Hostinger ou na Cloudflare.
- Provedor pago só com ZDR e sem coleta. O modelo local do VPS é o padrão onde servir. Hoje é
  `qwen2.5:3b`, numa máquina com 8 GB de RAM, 2 CPUs e sem GPU.
- O orquestrador manda as fases só aos donos de `HUGGSOS_DONOS`. O Huggs Central, antes Diário (Haiku pela assinatura, sem ZDR) pode
  ver demandas e dados pessoais por decisão do mantenedor de 04/12 (ADR-009 da ficha).
- Sudo no VPS só depois do "pode" do mantenedor pelo Telegram (`confirmacao pedir`), com o script mostrado.
- Nunca o valor de uma credencial em arquivo, commit, log ou resposta.
- TDD; suíte inteira verde a cada commit; Conventional Commits em português; push só na branch da fase;
  merge em `main` só com ordem do mantenedor.

## Abordagens

- **A. Donos de etapa permanentes + subagentes descartáveis (escolhida pelo mantenedor).** Um agente por
  etapa no OpenBot com prompt zero-shot; o dono abre 1..N subagentes que voltam PASS/ISSUES/BLOCKED com
  evidência. É o padrão do relatório: um dono por tarefa, juiz de outro fornecedor, parar antes do
  irreversível.
- B. Um orquestrador único que chama modelos direto, sem agentes nomeados. Mais simples, mas o mantenedor
  perde a conversa por etapa (`@revisor`, `@esteira`) e a divisão por responsabilidade.
- C. Times por domínio (logística, finanças…). Descartada: hoje só há um domínio pessoal e um mantenedor.

A abordagem A fica, mas entra por partes: primeiro um dono só, depois um por vez.

Quem move as fases é código determinístico (timer), não agente. Os agentes produzem artefatos e evidência;
quem decide é o portão em código e a política, que são testáveis.

## Desenho

### Camada 0: correções de fundação (antes de qualquer automação)

- `fase.mudou` gravado em todo caminho que muda a fase (hoje só na triagem por link). O `set_gancho_fase` não
  vai ser ligado em produção: o orquestrador varre a cada 10 min (decisão da Fase 5, em "Camada 4").
- Lease renovado durante o passo (batida a cada terço do prazo); quem perde o lease aborta sem efeito.
- `timeout` no `sqlite3.connect` de Eventos e Confirmações.
- O gasto do agente entra no mesmo rastreador de orçamento do perfil.

### Camada 1: sentidos

- Tabela `pulsos(servico, em)`. Cada serviço grava um pulso a cada volta: ponte, despachante, coletor,
  orquestrador e descoberta.
- O vigia (timer de 5 min) compara cada pulso com o intervalo esperado do serviço. Ele põe um aviso na
  outbox na primeira vez que um serviço atrasa e outro quando o serviço volta. Enquanto o atraso continua,
  não repete o aviso.

### Camada 2: descoberta

- Timer de hora em hora, aos 20 min (`huggsos-descoberta`, `cli.py descoberta rodar`; `descoberta sinais` só
  lista). Fontes em `core/descoberta.py`, nesta ordem:
  - `gatilho_banco`: o gatilho do banco (seção do banco);
  - `falhas_de_entrega`: 3 ou mais linhas da `outbox` em `falhou` no mesmo efeito, em 7 dias;
  - `falhas_de_passos`: o mesmo para `execucoes` em `falhou`, por tipo;
  - `demandas_paradas`: demanda em spike, spec, dev, review ou blocked há mais de 7 dias.
- A recorrência de notas fica fora: `core/recorrencia.py` já a propõe ao inbox, e duas fontes dariam duas
  propostas para o mesmo assunto. Métricas abaixo do portão ficam para quando houver portão medido.
- Cada sinal vira uma proposta de demanda com:
  - `origem`;
  - `evidencia` (caminho ou consulta);
  - `criterio_sucesso` (métrica, linha de base, alvo);
  - uma chave de deduplicação `(origem, assunto)`.
- Uma chave já aberta, ou recusada ou resolvida nos últimos 30 dias, não abre outra proposta (tabela
  `descobertas`). A demanda abre em intake sem triagem, e a política só avalia demanda triada.
- Máximo de 3 propostas novas por dia.

### Camada 3: decisão (política de autonomia)

Classe nova `autonomia` com papel `politica`. A política aprova os portões da demanda (triagem, visão e
aprovações por fase) quando **todos** valem:

- trilha `correcao_direta` ou `leve`;
- nenhuma resposta "sim" nas perguntas proibidas da triagem (regra de negócio, integração);
- critério de sucesso medível presente;
- a estimativa cabe no teto da demanda e no saldo do dia e do mês;
- menos de 2 demandas em andamento;
- sistema não pausado.

Senão, a demanda vai ao digest como "precisa de você", com o critério que falhou. Também vão sempre ao
mantenedor:
- T3 e T4;
- o que toca o banco de produção;
- o que é caro, ou seja, estimativa acima do teto por demanda.

A estimativa é o teto padrão da trilha no perfil (`execucoes.yaml`).

A decisão grava `aprovada_por = "politica"` e o motivo, e os portões aceitam o ator `politica`. Isso precisa
de uma ADR nova, a ADR-008. Ela também atualiza:
- `01-visao`: o envio automático ao próprio mantenedor deixa de ser não-meta;
- `05-prontidao`;
- `10-execucao`.

### Camada 4: entrega

**Orquestrador** (timer de 10 min, `huggsos-orquestrador`). Para cada demanda aprovada e não pausada:
- Manda a fase atual ao dono pelo relay existente. O campo `agente` é validado contra a lista do OpenBot.
- Espera a entrega com lease e reserva de orçamento em volta, e respeita o limite de 30 mensagens por hora
  por agente.
- Roda o portão em código da fase e avança ou devolve.
- A devolução fora de REVIEW é uma nova geração na mesma fase, contada por fase em `transicoes`. REVIEW → DEV
  continua a única volta de fase. Na terceira devolução, BLOCKED.

**Gancho de fase (decisão da Fase 5, 03/12).** O orquestrador não usa o `set_gancho_fase`. Ele varre SPIKE e
SPEC a cada 10 min, e uma fase leva horas; o gancho só tiraria até 10 min de espera e traria um segundo caminho de
envio, fora do lease e do limite por hora. O gancho fica no serviço de demandas porque a geração de artefatos o
usa, mas nada de produção o registra.

**Como a volta trata a demanda (Fase 5).**
- Cada geração da fase é uma execução `fase`. Devolução é a execução `falhou`, contada por demanda e fase.
- A resposta do dono é o objeto inteiro (`{"achado"}` ou `{"plano", "teste_reproducao"}`). O portão julga o
  objeto, e só essas chaves viram artefato; o resto da resposta não toca a demanda.
- SPEC é tratada antes de SPIKE: a demanda que passa da SPIKE só recebe a SPEC na volta seguinte.
- Os envios por agente ficam em `envios_dono`. Quem não foi mandado (dono desligado, sem orçamento) fica em
  `orquestrador_espera`, que o digest lê.

**Portão em código por fase.** Substitui o revisor por modelo até a Fase 0, e depois continua antes dele.
- SPIKE e SPEC: o artefato existe, valida no esquema, cita a evidência da proposta e repete o critério de
  sucesso com métrica, linha de base e alvo.
- DEV:
  - testes da suíte verdes;
  - pelo menos um teste novo que falha na base e passa na branch, provado rodando os dois;
  - o diff só toca os caminhos declarados no plano;
  - nenhum segredo no diff.
- REVIEW: depois da Fase 0, o parecer do juiz de outro fornecedor (Gemini via Vertex com ZDR, ou Claude via
  API com ZDR, o que não produziu o código). Antes da Fase 0, REVIEW é só o portão de DEV.

**Evidência obrigatória.** Todo PASS de dono ou subagente grava em `evidencias`:
- os comandos rodados;
- a saída deles;
- o teste falhando antes e passando depois;
- a métrica medida.

Um PASS sem evidência vira ISSUES.

**Executor de código** (adaptador): cria worktree e branch próprias, roda os testes e marca "PR pronto". Fica
desligado até haver um provedor permitido que produza código e a credencial de push no VPS. Sem ele, a
demanda para em DEV e aparece no digest.

**Merge automático até a Fase 0.** Só entra no lote a demanda `correcao_direta` cujo portão de DEV provou o
teste falhando antes. Uma demanda `leve` espera o juiz.

**Digest diário** (08:00, uma mensagem). Mostra o que foi feito, o que foi medido e o que espera o
mantenedor. Para cada item do lote mostra:
- o diff resumido (arquivos e linhas);
- a evidência (teste antes e depois);
- o resultado medido.

Cada item tem o seu botão de aprovar. Um botão "aprovar tudo" só aparece quando todos os itens têm evidência
verde.

Depois do "sim", um executor determinístico (não é ferramenta de agente) faz o merge da branch aprovada e
roda o script de deploy existente. Ele toca só aquele item e grava o resultado.

**Pausa.** `/pausar` e `/retomar` na ponte são comandos e não vão a agente. Gravam um interruptor que
descoberta, política e orquestrador leem antes de cada volta.

### Agentes: um por vez

- **Primeiro dono: Esteira.** Leva uma demanda real de ponta a ponta: abre, especifica, planeja e entrega o
  artefato de cada fase. Usa subagentes quando precisar.
- **Regra de entrada.** O próximo dono só entra quando o atual tiver pelo menos 5 fases entregues e uma taxa
  de aprovação no portão de pelo menos 80%. O digest mostra a taxa.
- **Ordem prevista** dos próximos donos, cada um tirando uma fase do Esteira:
  1. Especificador;
  2. Planejador;
  3. Triador;
  4. Pesquisador-líder;
  5. Arquivista.

  Os revisores Claude e Gemini entram com a Fase 0 e são juízes, não donos.
- **O Huggs Central vê demandas (ADR-009, 04/12).** Roda sem ZDR, e o mantenedor aceitou; nada irreversível vira
  ferramenta dele.
- **Modelo do dono até a Fase 0.** Usa um modelo local no OpenBot, se o OpenBot aceitar modelo local por
  agente; isso será verificado no plano. Se não aceitar, o Esteira fica desligado, e o motor para antes de
  mandar a fase, com aviso no digest.
- Prompts em `agentes/<nome>/instrucoes.md` e subagentes em `agentes/<nome>/subagentes/*.md`, com teste de
  formato; o deploy instala. Só existem os prompts dos donos ligados.
- O MCP `cerebro` ganha `abrir_demanda(titulo, descricao)` e `estado_demanda(id)`; nada irreversível vira
  ferramenta. A unidade do `cerebro-mcp` passa a ser versionada.
- **Roteamento na ponte.** A ponte roteia por `@prefixo`, com o mapa num arquivo de configuração no VPS:
  - sem prefixo, vai ao Huggs Central;
  - prefixo desconhecido devolve a lista;
  - a regra de não repetir a resposta anterior vale por agente.

### Banco: SQLite agora, PostgreSQL quando o gatilho disparar

Pedido do mantenedor em 03/12: avaliar a troca para PostgreSQL e trocar quando chegar a hora.

**Hoje.** Um arquivo SQLite em WAL deixa leituras em paralelo, mas uma escrita por vez. Em 03/12 gravam
nele:
- quatro serviços: painel, ponte, despachante e agente;
- três timers: coletor, briefing e relatório.

Nos 7 dias até 03/12, o log do VPS não teve nenhum `database is locked`. O `timeout` da Fase 1 é prevenção,
não correção de falha vista.

**Medição (Fase 2).** O vigia conta:
- as esperas por trava acima de 1 s;
- os `database is locked` que passarem do `timeout`.

Os dois números entram no digest.

**Gatilho para abrir a demanda de troca.** Vale qualquer um:
- mais de 5 `database is locked` num dia, depois do `timeout`;
- espera por trava acima de 1 s em mais de 1% das escritas, numa semana;
- mais de um processo do orquestrador ou do executor gravando ao mesmo tempo (limite de demandas em
  andamento acima de 2);
- o banco precisar ser lido ou gravado de outra máquina.

Só o primeiro é medido e aberto pela descoberta (`gatilho_banco`: algum dia dos últimos 7 com mais de 5
bloqueios na tabela `travas`, somando os serviços). Os outros ficam fora: "1% das escritas" não tem
denominador medido; "mais de 2 em andamento" é uma constante da política; "acesso remoto" é decisão humana.

**Quando disparar.** A descoberta abre a demanda sozinha, com os números como evidência. A demanda vai ao
mantenedor (T3: banco e arquitetura), não à política. O PostgreSQL só escuta em socket Unix ou loopback,
nunca em 0.0.0.0. A troca passa pelo acesso ao banco que já existe (`core/nucleo/banco.py`, `_conectar` e
`_connect`) e precisa de uma ADR.

## Fases de entrega

1. Fundação (camada 0), pausa e tetos.
2. Sentidos (pulsos e vigia, com a contagem de travas do banco).
3. Política e ADR-008.
4. Descoberta.
5. Portões em código, evidência, orquestrador com o Esteira como único dono, digest por item, medição do
   efeito.
6. Roteamento `@prefixo`, ferramentas do `cerebro`, taxa de aprovação por dono.
7. Executor de código e merge do lote (desligados até a Fase 0 e até haver a credencial de push).

Cada fase é publicada no VPS e provada antes da próxima. Os donos seguintes entram pela regra de entrada,
não por fase.

## Bloqueios que só o mantenedor resolve

- **Fase 0 (ZDR):**
  - organização na API da Anthropic com ZDR ligado (via vendas);
  - Vertex AI com cache desligado, `store=false` e sem grounding.

  Sem a Fase 0 não há juiz, e só `correcao_direta` com teste provado entra no lote. O Huggs Central hoje roda com a
  assinatura do mantenedor, que não é ZDR.
- Criar os agentes no OpenBot pela interface web (posso fazer pelo Chrome dele). Primeiro só o Esteira.
- Credencial de push no VPS para o executor abrir PR.
- Ligar os executores da Fase 7: `HUGGSOS_EXECUTOR_CODIGO=1` liga o executor de código (com `HUGGSOS_REPO`,
  `HUGGSOS_BASE`, `HUGGSOS_TESTES` e o produtor da Fase 0); `HUGGSOS_MERGE_LOTE=1` liga o merge do lote (com
  `HUGGSOS_DEPLOY` opcional).
- Merge em `main` deste trabalho.

## O que fica para o construtor

- Nomes de tabelas e colunas além dos citados.
- Intervalos exatos dos timers, dentro do que está acima.
- O texto do digest e dos avisos.
- Como cada fonte de descoberta calcula o sinal.
- O esquema de cada artefato no portão de SPIKE e SPEC.
