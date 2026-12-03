# Fluxo automático de demandas do HuggsOS

Data: 2026-12-02. Situação: desenho para aprovação; nada construído.

> Atualização de 2026-12-02: o canal do aviso passou do WhatsApp (Evolution) para um bot do Telegram
> (ADR-007 da ficha `assistente-pessoal`). Onde este texto diz WhatsApp ou Evolution, leia Telegram e Bot API.

## 1. Intenção

Hoje o fluxo de uma demanda é todo manual: criar, triar, gerar documentos, aprovar e mudar de fase são
comandos de terminal ou cliques no painel. O mantenedor quer que a demanda ande sozinha, com agentes fazendo
o trabalho de cada fase de ponta a ponta (documentos, código e mudanças no servidor), e que ele só entre
nos portões, confirmando pelo celular. "O agente pode ir até a lua, desde que os mecanismos estejam
configurados": o trabalho deste desenho é definir esses mecanismos e o passo a passo, antes de código.

## 2. Objetivos, não objetivos e antiobjetivos

**Objetivos**

- Uma demanda criada pelo chat do harness anda sozinha até `Feito`, parando só onde precisa de confirmação.
- Cada confirmação chega como mensagem no WhatsApp do mantenedor, com um link que abre a decisão no painel.
- Agentes do OpenBot fazem o trabalho; o mantenedor acompanha pelo harness, pelo painel e pelo OpenBot.
- Toda mudança no servidor passa por um mecanismo declarado no repositório, nunca por script improvisado.
- Os scripts soltos de hoje (seção 10) viram módulos ou mecanismos.

**Não objetivos (por enquanto)**

- App próprio para confirmar (vem depois; agora é link).
- Botões nativos do WhatsApp.
- Mais de uma pessoa aprovando.

**Antiobjetivos** (falha mesmo que funcione)

- Um agente aprovar o próprio trabalho, ou qualquer confirmação acontecer sem o mantenedor.
- Uma mensagem sair para outra pessoa que não o mantenedor, ou com texto escolhido por um agente.
- Conteúdo da demanda passar pelo intermediário de webhooks da nightly-labs.
- O servidor acumular units, crons e arquivos criados à mão por agente.
- Gasto sem teto.

## 3. Restrições já existentes

- Ficha `assistente-pessoal`: "envio automático de qualquer coisa em nome da pessoa" é não objetivo
  (`01-visao.md`), e o CA4 manda pedido de envio virar rascunho. Decisão do mantenedor em 2026-12-02:
  **mensagem de confirmação para ele mesmo pode**. Precisa de ADR nova na ficha antes do código.
- O usuário `openbot` não alcança o socket do painel (provado em 2026-12-02); essa propriedade é a garantia
  de que agente não aprova. Tem de continuar valendo.
- Cérebro só em loopback ou socket Unix; nada em `0.0.0.0`; portas no firewall não se abrem.
- Perfil `pessoal` sem provedor pago para o motor. Os agentes do OpenBot usam as assinaturas do mantenedor.
- O OpenBot (nightly-labs) não tem API de execução. O que existe:
  - **Rotinas por webhook**: requisição assinada (HMAC-SHA256, segredo por rotina) para uma URL pública
    registrada pela conta; passa por um intermediário que não tem o segredo e não guarda requisições
    com o host desligado. Corpo JSON com `type` e `data`, até 512 KiB. O agente recebe a instrução da
    rotina mais o evento, marcado como dado externo; não ganha ferramentas nem pula aprovações. Até 64
    rotinas por host. Fonte: `docs/webhooks.md` e PR #1520 do repositório `nightly-labs/openbot`.
  - Cada agente tem **uma** área de trabalho fixa (`~/OpenBot/Agents/<id>`) e fila FIFO.
  - O socket de controle só faz status, login e nome; não inicia tarefa.
  - O histórico de execuções das rotinas aparece no desktop e na web, não no celular.
- A Evolution API hoje roda em Docker no computador do mantenedor; vai para a VPS (decisão do mantenedor).

## 4. Caminhos considerados

1. **Harness chama o webhook do OpenBot e o OpenBot faz tudo.** Menor, mas estado, portões e áreas de
   trabalho ficam espalhados num produto de terceiros.
2. **Motor próprio rodando agentes sem interface (o executor de `feat/etapas-e-teto`), OpenBot só para
   conversa.** Controle total, mas os agentes não aparecem no OpenBot, o que contraria o pedido.
3. **Híbrido (escolhido).** O cérebro é dono dos eventos, dos portões e das áreas de trabalho; o OpenBot
   só executa, acionado por webhook com o número da demanda; o agente lê e entrega tudo pelo MCP do cérebro.

O mantenedor escolheu o harness no app do Claude (caminho A da conversa). A escolha do caminho 3 foi feita
pelo assistente, a partir do que o mantenedor disse (agentes no OpenBot, mecanismos bem estruturados do
nosso lado); o mantenedor deve confirmá-la ao ler este documento.

## 5. Peças

| Peça | Onde roda | Papel |
|---|---|---|
| **Harness** | App do Claude, com um conector personalizado | Chat onde o mantenedor cria e acompanha demandas |
| **MCP do harness** | VPS, publicado pela Cloudflare | Ferramentas do harness: criar demanda, ver estado, ver eventos. Nunca aprova |
| **Cérebro** | VPS, `cerebro`, loopback | Banco de demandas, registro de eventos, portões |
| **Despachante** | VPS, serviço novo | Reage a eventos: prepara área de trabalho, aciona o OpenBot, pede confirmação |
| **OpenBot** | VPS, `openbot` | Agentes que fazem o trabalho, usando o MCP do cérebro |
| **Painel (HuggsOS)** | VPS, socket Unix, `os.huggs.tech` | Página de confirmação aberta pelo link; quadro |
| **Evolution API** | VPS, loopback | Só envia mensagem para o número do mantenedor |
| **Aplicador** | VPS, serviço novo com sudo restrito | Aplica mudanças declaradas no servidor depois da confirmação |

## 6. Eventos

Um evento é uma linha imutável no banco de demandas (tabela nova `eventos`): id, demanda, tipo, quando,
quem (papel ou agente), dados. Tudo que acontece vira evento; o despachante e o painel leem dali.

| Tipo | Quem gera | O que dispara |
|---|---|---|
| `demanda.criada` | harness | despachante pede rascunho de triagem ao agente |
| `agente.acionado` | despachante | webhook para a rotina do OpenBot com `{demanda, tarefa}` |
| `artefato.entregue` | agente (MCP) | cérebro confere o formato; se a fase precisa de confirmação, `confirmacao.pedida` |
| `confirmacao.pedida` | cérebro | despachante manda WhatsApp com o link |
| `confirmacao.respondida` | painel (só o mantenedor) | aprovada: segue; devolvida: agente reacionado com o motivo |
| `fase.mudou` | cérebro | despachante aciona o agente da próxima fase |
| `area.preparada` | despachante | branch e área de trabalho prontas para o agente |
| `merge.pedido` / `merge.feito` | agente / aplicador | portão de merge |
| `publicacao.pedida` / `publicacao.aplicada` | agente / aplicador | portão de publicação no servidor |
| `teto.alerta` / `teto.atingido` | cérebro | 80%: aviso no WhatsApp; 100%: para e pede confirmação para subir o teto |
| `demanda.bloqueada` / `demanda.cancelada` | painel | despachante para de acionar |
| `agente.sem_resposta` | despachante | prazo vencido sem entrega: WhatsApp de aviso, demanda fica parada |

## 7. Passo a passo de uma demanda

Exemplo: "Backup diário do vault", trilha operacional. Nos passos marcados com **WhatsApp**, a demanda para
até o mantenedor responder.

1. **Criar.** No harness: "nova demanda: backup diário do vault, projeto assistente-pessoal". O MCP do
   harness cria a demanda em `intake` e grava `demanda.criada`.
2. **Rascunho de triagem.** O despachante aciona o agente com a tarefa `triar`. O agente lê a demanda e a
   ficha pelo MCP e entrega as quatro respostas e uma trilha sugerida (`artefato.entregue`).
3. **WhatsApp: aprovar a triagem.** Mensagem: "DEM-003 · Backup diário do vault: triagem pronta, trilha
   sugerida operacional. Abrir: <link>". O link abre a página de confirmação com as quatro respostas, a
   trilha e o que ela vai cobrar (o caminho do cartão). Botões: Aprovar com esta trilha, Trocar trilha,
   Devolver com motivo, Cancelar.
4. **Entrada → Spike.** Aprovada a triagem, o cérebro muda a fase e grava `fase.mudou`.
5. **Área de trabalho.** Na primeira fase que mexe em repositório, o despachante cria a branch
   `dem/003-backup-diario-do-vault` e a área de trabalho da demanda (seção 9) e grava `area.preparada`.
6. **Trabalho da fase.** O despachante aciona o agente com a tarefa da fase. Ele produz o que a trilha
   cobra (na completa: visão, histórias, telas, regras; na operacional: nada até a entrega), entregando cada
   peça pelo MCP. Documento entregue nasce `proposta`.
7. **WhatsApp: aprovar documentos** (só nas trilhas que cobram). Um link por fase, com os documentos da
   fase. Aprovou tudo: a fase avança sozinha. Devolveu: o agente é reacionado com o motivo.
8. **Dev.** O agente trabalha na área de trabalho, faz commits na branch da demanda e roda os testes.
   Nunca faz push para `main`.
9. **WhatsApp: merge.** O agente pede merge com o resumo e o resultado dos testes. O link mostra o diff
   resumido e os testes. Aprovado: o aplicador faz o merge e grava `merge.feito`.
10. **WhatsApp: publicação** (só se a demanda muda o servidor). O agente não mexe no servidor: ele entrega
    uma mudança declarada (seção 8). O link mostra exatamente o que vai mudar (unit, timer, pasta, pacote).
    Aprovado: o aplicador aplica, roda as verificações declaradas e grava `publicacao.aplicada` com a
    saída.
11. **Revisão → Feito: WhatsApp de aceite.** O agente entrega a evidência (no backup: uma restauração de
    teste). O link mostra a evidência. Aprovado: `Feito`.

Em qualquer passo: teto atingido, prazo vencido ou erro viram WhatsApp de aviso e a demanda fica parada,
visível no quadro. Bloquear e cancelar seguem pelo painel.

## 8. Mecanismos

| Mecanismo | Regra |
|---|---|
| **Só o mantenedor confirma** | Confirmar só pelo painel (socket que o `openbot` não alcança), atrás do Access. O link carrega um código de uso único, com validade, ligado à demanda e ao evento; o MCP do harness não tem ferramenta de aprovar |
| **Mensagem fixa** | Destinatário único lido de variável de ambiente; texto de modelos fixos com id, título e tipo de confirmação. Nenhuma ferramenta de agente recebe número ou texto |
| **Nada de conteúdo no webhook** | O corpo leva só `{type, data: {demanda, tarefa, evento}}`; o agente busca o resto pelo MCP |
| **Branch e área por demanda** | Branch `dem/<id>-<slug>`, área de trabalho própria; nunca `main` |
| **Teto por demanda** | Os agentes usam assinaturas, sem custo por chamada, então o teto em dólar de `feat/etapas-e-teto` não mede nada aqui. O teto conta **acionamentos** e **horas de agente** por demanda (padrão do perfil; aviso em 80%, para em 100% e pede confirmação para subir). O custo equivalente em dólar das etapas fica só informativo |
| **Servidor só por declaração** | Mudança no servidor é um arquivo declarativo no repositório (por exemplo `infra/servicos/<nome>.yaml`: unit, timer, usuário, pastas, verificações). O aplicador só sabe aplicar esse formato, com a lista fechada de ações; nada de shell vindo do agente |
| **Lista de comandos do agente** | Comandos na área de trabalho seguem a política central (`core/policy`); fora dela, recusa e evento |
| **Rastro** | Cada chamada de ferramenta passa pelo broker e vai ao trace; cada passo vira evento visível no cartão |
| **Freio** | Bloquear ou cancelar no painel corta o acionamento seguinte; o agente confere a fase antes de cada entrega |

Ferramentas novas no MCP do cérebro para agentes: `minha_tarefa(demanda)`, `entregar_artefato`,
`registrar_progresso`, `pedir_merge`, `pedir_publicacao`. Nenhuma aprova, muda fase protegida ou envia
mensagem.

## 9. Área de trabalho

O OpenBot dá uma pasta fixa por agente; a demanda precisa de uma por demanda. Decisão do assistente: a
oficina fica **dentro** da área do agente, onde ele com certeza trabalha:
`~/OpenBot/Agents/<id>/oficina/<repositorio>` é um clone dedicado do repositório da ficha (campo
`repositorio` do `ficha.md`; para o HuggsOS, `HuggsF/second-brain-open`), e cada demanda ganha um
`git worktree` em `.../oficina/<repositorio>-wt/<demanda>`. O despachante cria o worktree (como `openbot`,
por uma ação fechada do aplicador) e passa o caminho na tarefa. O cérebro continua sem acesso de escrita do
`openbot`. A credencial de push da branch da demanda é uma chave de implantação daquele repositório, que só
o aplicador usa: o agente faz commit, o aplicador faz o push e, depois da confirmação, o merge.

## 10. Scripts que viram mecanismo ou módulo

| Hoje | Destino |
|---|---|
| `~/setup-cerebro.sh` na VPS, fora do repositório | Declarações em `infra/` (usuário, pastas, clone, venv, unit do cérebro) aplicadas pelo aplicador |
| `scripts/atualizar-painel.sh` | Declaração do serviço do painel + verificações declaradas |
| Drop-in `cerebro-mcp.service.d` | Parte da declaração do cérebro |
| Endurecimento à mão (ufw, ssh, fail2ban, cloudflared) | Declaração de base da VPS, aplicada e conferida pelo aplicador |
| Túnel local e triagem por `ssh` desta sessão | Somem: o harness e o link cobrem |
| `feature/agent-event-bus` (`start-*.ps1`, scripts de geração) | Avaliar o barramento de eventos antigo antes de escrever a tabela `eventos`; o resto é legado |
| `scripts/hooks/execucao_hook.py` (`feat/etapas-e-teto`) | Entra com o merge das etapas |

## 11. Ordem de construção

Cada fatia é uma branch com testes, auditoria na ficha e verificações na VPS.

1. **Eventos e confirmação por link.** Tabela `eventos`, página de confirmação no painel com código de uso
   único, ADR da mensagem para si mesmo, Evolution na VPS só enviando, despachante mandando o WhatsApp.
   Pronto quando: uma triagem gravada à mão gera a mensagem, e o link aprova.
2. **Agente pelo MCP.** Ferramentas de demanda no MCP do cérebro, rotina por webhook no OpenBot com
   assinatura, despachante acionando. Pronto quando: a triagem do passo 2 sai do agente sozinha.
3. **Área de trabalho e merge.** Merge de `feat/etapas-e-teto` (teto), oficina com worktree por demanda,
   portão de merge.
4. **Servidor por declaração.** Formato `infra/`, aplicador, migração dos scripts da seção 10.
5. **Harness.** MCP do harness publicado pela Cloudflare, com autenticação, e o conector no app do Claude.

## 12. Decisões do assistente na revisão do desenho

Um revisor sem o contexto da conversa levantou sete perguntas. Todas foram fechadas assim; o mantenedor
pode trocar qualquer uma ao ler.

1. **Onde o agente trabalha:** dentro da própria área do OpenBot (seção 9), porque não está documentado que
   o agente trabalhe fora dela.
2. **Como o teto mede:** por acionamentos e horas de agente, não em dólar (seção 8).
3. **Quantos agentes:** começa com **um** agente executor, numa rotina; as demandas entram na fila dele uma
   por vez. O prazo de `agente.sem_resposta` conta a partir do primeiro `registrar_progresso` daquele
   acionamento, não do envio do webhook, para não punir a espera na fila. Um agente por fase fica para
   quando a fila incomodar.
4. **Repositório e merge:** o da ficha (`repositorio` do `ficha.md`). O aplicador faz o merge na `main`
   desse repositório e o push depois da confirmação de merge. Se o repositório for o do próprio cérebro, o
   merge **não** implanta nada: implantar é um pedido de publicação separado, com o seu próprio portão.
5. **Quem chama o MCP:** hoje o cérebro escuta em loopback sem autenticação, e qualquer processo local o
   alcança. Na fatia 2, cada cliente (agente executor, despachante, MCP do harness) recebe um token próprio,
   lido de arquivo do seu usuário, e a identidade da chamada passa a vir do token, não de uma constante.
   Ferramenta de agente com token de outro papel é recusada. Isso fecha também o campo "quem" dos eventos.
6. **O aplicador e ele mesmo:** o aplicador não aplica a própria declaração, nem a regra de `sudo` dele,
   nem a do despachante. Essas três ficam num bootstrap manual revisado, fora da lista fechada de ações.
   Assim ele não consegue ampliar o próprio poder.
7. **Barramento antigo (`feature/agent-event-bus`):** é um log em arquivo, sem consumidores nem garantia
   de entrega. Não serve de base para a tabela `eventos`, que precisa de leitura por consumidor e de
   posição de leitura. Aproveita-se só a regra dele de gravar o evento sem o conteúdo, guardando apenas o
   tamanho.

## 13. Em aberto (dependem do mantenedor)

- **Autenticação do MCP do harness.** O app do Claude chama o conector a partir dos servidores da
  Anthropic: o Access por e-mail não serve. Precisa de OAuth no próprio MCP ou de um mecanismo do Access
  que o conector aceite. Fica com o mantenedor junto da rota da Cloudflare.
- **Evolution na VPS.** Imagem, banco que ela exige e a sessão do WhatsApp (o número que envia e o que
  recebe são o mesmo?).
- **Chave de implantação** do repositório da ficha para o aplicador (seção 9): criar no GitHub.
- **Webhook com o host desligado.** O intermediário não guarda a requisição: o despachante precisa
  reenviar enquanto não houver `artefato.entregue` ou recibo.
