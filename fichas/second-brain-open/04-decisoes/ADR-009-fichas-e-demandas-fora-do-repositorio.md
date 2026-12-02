---
id: ADR-009
status: aceito
data: 2026-12-02
---
# Fichas e banco de demandas podem morar fora do repositório

## Contexto

O [ADR-008](ADR-008-perfis-fora-do-repositorio.md) tirou o perfil do repositório com `BRAIN_PROFILES_DIR`.
As fichas continuavam fixas em `fichas/` (`config.py`, usado pelo grupo `ficha` do `cli.py`, pela
verificação do produto da triagem e por `core/docs_registry.py`), e o banco de demandas em
`.runtime/demands.db` (`cli.py`, `core/demand_lifecycle.py` e `core/geracao/ligacao.py`). Uma instância
pessoal, como a do HuggsOS na VPS, tem projetos e pedidos que não podem ir para um repositório público, e o
painel precisa lê-los do mesmo lugar que o `cli.py` grava.

## Opções consideradas

1. **Variáveis `BRAIN_FICHAS_DIR` e `BRAIN_DEMANDS_DB`, com o padrão atual quando ausentes.** Mesmo
   mecanismo do vault e dos perfis (`_caminho` em `config.py`).
2. **Uma variável só para a raiz da instância** (fichas, banco e perfis debaixo dela). Menos variáveis,
   mas muda o significado das que já existem e obriga um layout.
3. **Ligação simbólica de `fichas/` para fora.** Sem código, mas um `git add -A` publica o conteúdo e o
   Windows exige privilégio para criar o link.

## Decisão

Opção 1. `settings.fichas_dir` e `settings.demands_db` saem de `_caminho`; caminho relativo resolve contra
a raiz do repositório, variável vazia vale o padrão. Todo ponto que montava esses caminhos passa a ler a
configuração, inclusive o padrão do `DemandLifecycleService`. Um teste roda o `cli.py` com as duas
variáveis num diretório temporário e confere que nada em `fichas/` e `.runtime/` do repositório muda.

**Ligação entre demanda e ficha.** O banco não tem coluna de projeto. A ficha de uma demanda é o
`produto` da triagem (`artefacts.triagem.produto`, ADR-007); antes da triagem, vale
`classification.projeto`, gravado por `cli.py demanda nova --projeto <slug>`. `classification` já é um
JSON livre, então o esquema do banco não muda. O painel agrupa por esse valor; demanda sem nenhum dos
dois fica fora do quadro de qualquer ficha e aparece só na lista geral.

## Consequências

- Quem roda uma instância pessoal define quatro variáveis: `BRAIN_VAULT_DIR`, `BRAIN_PROFILES_DIR`,
  `BRAIN_FICHAS_DIR` e `BRAIN_DEMANDS_DB`. Na VPS do HuggsOS: `/srv/huggsos/fichas` e
  `/srv/huggsos/runtime/demands.db`, nos dois serviços (painel e `cerebro-mcp`).
- O diretório externo de fichas precisa de `_modelos/` para `cli.py ficha nova` funcionar.
- A evidência citada numa auditoria continua relativa à raiz do repositório (`settings.base_dir`), não ao
  diretório de fichas: ela aponta código.
- Se a triagem trocar o produto, a demanda muda de ficha no painel; a classificação inicial fica só como
  histórico.
