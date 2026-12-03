---
etapa: construcao
data: 2026-12-03
veredito: verde
criterio: "Fase 5 com modelo real: o agente ReAct roda no VPS, pausa no envio, o mantenedor aprova e ele termina"
evidencia: tests/test_agente_react.py
---
# Auditoria de construção: agente com modelo local no VPS

A auditoria `2026-12-02h` provou o portão da Fase 5 com um roteiro no lugar do modelo e deixou pendente o modelo real. Isso foi resolvido sem provedor pago: o agente agora roda com o `qwen2.5:3b` no Ollama local.

## Instalação no VPS

O mantenedor autorizou pelo Telegram (pedido 9):
- o download da imagem oficial `ollama/ollama` e do modelo;
- o contêiner, que escuta só em `127.0.0.1:11434`;
- `local_model` no perfil `pessoal`, com uma cópia do perfil anterior guardada ao lado.

Nenhum conteúdo de tarefa sai da máquina, e não há chave nem custo.

## Unit `huggsos-agente`

A unit roda `cli.py agente rodar`:
- é instalada só quando o contêiner existe;
- espera o Ollama responder antes de subir;
- escreve só em `runtime/`;
- só fala com localhost (`IPAddressDeny=any`, `IPAddressAllow=localhost`).

## O que a prova real mudou no código

- **Laço de repetição:** o modelo de 3B entrava em laço (`token repeat limit reached`) ao gerar JSON dentro da string `argumentos`.
  - Com cliente local, o esquema pede `argumentos` como objeto. Com nuvem continua texto, porque o modo estrito não aceita objeto livre.
  - Uma cadeia que mistura os dois é recusada.
  - O histórico guarda sempre texto, que é o que o painel mostra.
- **Envio repetido (execução 4):** depois de enviar, o modelo pediu o mesmo envio três vezes. O mantenedor aprovou três e recusou o quarto.
  - O portão segurou: cada ok soltou uma mensagem só, e a recusa encerrou a execução.
  - O comportamento ainda estava errado. Agora vale um envio por ferramenta em cada execução.
- **Execução que não termina (execução 5):** saiu uma mensagem com um ok, mas o modelo não respondia e a execução caiu no limite de voltas.
  - Pedir de novo um envio já feito agora vira a resposta final.

## Revisão

Uma revisão independente rejeitou a primeira versão. Os achados foram corrigidos em `c80941a`:
- **Cadeia mista:** o mesmo esquema ia a todos os provedores da cadeia. Agora uma cadeia mista é recusada.
- **Checkpoint antigo:** um checkpoint com a observação antiga (`enfileirado`) não contava como envio feito.
- **Guarda sem teste:** a guarda de envio repetido gravado no checkpoint ficou coberta por teste.
- **Resposta final:** ela dizia "enviada" quando a mensagem só tinha sido posta na fila.
- **Unit:** ela não esperava o Ollama, escrevia em toda a base e não tinha restrição de rede.

## Prova no VPS, em 2026-12-03 (UTC)

Execução 6, com o objetivo de buscar nas notas e avisar o mantenedor com um resumo:
- buscou nas notas reais;
- parou no envio às 03:35:33, e o aviso com o link saiu pelo Telegram;
- o mantenedor aprovou às 03:36:29 pelo link;
- a mensagem saiu uma vez (outbox 20, entregue às 03:36:45);
- a execução concluiu às 03:36:46.

Execução 7, já com a unit restrita, fez só leitura e concluiu.

Cada volta do modelo leva de 3 a 20 segundos na CPU do VPS.

## Testes

- `tests/test_agente_react.py`: 12 testes.
- Suíte completa: 1941 testes passaram.

## Fica para depois

- O modelo de 3B é fraco no raciocínio: às vezes responde sem usar a ferramenta pedida (execução 3). Um provedor de nuvem com retenção zero continua possível. É só trocar a cadeia do perfil, sem misturar.
- O gasto do agente (zero, com o modelo local) segue fora do tracker do perfil.
