# Notas: achar e ler em segundos

## Propósito

Responde "o que eu já sei ou decidi sobre isto?" sem abrir o editor. Reúne as notas recentes do vault e a
busca textual numa tela só leitura. Só o mantenedor vê. A pergunta em linguagem natural continua no
copiloto, que responde com a fonte; os links das fontes abrem aqui (`/notas?caminho=`).

## Hoje

- Sem busca, a lista mostra as notas recentes; com busca, os resultados (FTS5 com BM25) com o trecho e os
  termos destacados. Resultado de ficha leva à página do projeto.
- Leitor que renderiza o Markdown com sanitização.

## Estudo de mercado (04/12)

| Produto | Padrão | Fonte |
|---|---|---|
| Obsidian | Operadores `file:`, `path:`, `tag:`, `section:` e buscas recentes | https://obsidian.md/help/plugins/search |
| Obsidian | Seletor rápido por nome e apelido; vazio mostra as recentes | https://obsidian.md/help/plugins/quick-switcher |
| Obsidian | Menções com link e sem link (o título aparece como texto) | https://obsidian.md/help/plugins/backlinks |
| Bear | Buscas especiais combináveis (`@today`, `@lastXdays`, `@date`, `-termo`) | https://bear.app/faq/how-to-search-notes-in-bear/ |
| Notion | Filtros de título e data; o padrão favorece o título e o editado recente | https://www.notion.com/help/search |
| Raycast | Ordena por frequência com recência; fixadas no topo | https://manual.raycast.com/notes |

Não abertos: Reflect, Mem, Logseq e Readwise. Leitura: dá para chegar perto desses produtos sem
embeddings, usando o frontmatter (`type`, `status`, `date`), o FTS5 e links `[[ ]]`.

## Feature e requisitos

**N1. Abrir nota pelo título (Ctrl+K).** Diálogo que filtra por título enquanto se digita (prefixo no
FTS5), mostra as recentes quando vazio e abre a nota com Enter.
- Aceite: Ctrl+K, "back", Enter abre "Backup do vault". Esc fecha. Funciona em qualquer tela do
  mantenedor; a colaboradora não tem o atalho.

**N2. Operadores de busca.** `tipo:`, `pasta:`, `desde:AAAA-MM-DD` e `-termo`, combinados com o texto.
Viram filtro na consulta ao índice, não no front.
- Aceite: `tipo:decisao banco` só devolve notas com `type: decisao` que tenham "banco". Operador
  desconhecido é tratado como texto. Teste da rota com o caminho de recusa (data inválida).

**N3. Citada por e menções.** No leitor, "Citada por" (notas com `[[título]]`) e "Menções" (o título
como frase exata em outras notas), calculados no `sync`.
- Aceite: uma nota citada por duas outras mostra as duas, com link.

**N4. Ranking com recência e frequência.** O BM25 ganha um bônus pequeno por título, por edição recente
e por abertura recente; o peso fica no perfil.
- Aceite: o `retrieval-eval` existente não piora o recall com o bônus ligado.

## Métricas

- Mediana de teclas até abrir a nota abaixo de 5 (N1).
- Buscas sem resultado em queda e uso de operador (N2).
- Cliques em "Citada por" por leitura (N3).
- MRR@5 nas consultas reais e recall do `retrieval-eval` (N4).

## Roadmap da tela

Onda 1: N1. Onda 2: N2. Onda 3: N3 e N4. Buscas salvas ficam fora até alguém repetir a mesma busca toda
semana.

## O que não copiar

Grafo visual, embeddings para "relacionadas", consultas embutidas em nota, filtros de criador e de
espaço de time, ranking configurável pela tela.
