---
id: ADR-008
status: proposto
data: 2026-12-02
---
# Perfis podem morar fora do repositório

## Contexto

O núcleo lê o perfil ativo em `profiles/<nome>/` dentro do repositório (`PROFILES_DIR` em
`core/local_tasks/profile.py`, usado também por `core/geracao/ligacao.py` e pelo `cli.py`). O vault já sai
do repositório pela variável `BRAIN_VAULT_DIR` (`config.py`). Uma instância pessoal, como a do assistente
descrito em `fichas/assistente-pessoal/`, tem vocabulário, catálogos e cadeia de provedores que não podem
ir para um repositório público.

## Opções consideradas

1. **Variável `BRAIN_PROFILES_DIR`, com o padrão atual quando ausente.** Mesmo mecanismo do vault; o
   perfil pessoal mora num diretório ou repositório privado.
2. **Perfil pessoal em `profiles/<nome>/` com entrada no `.gitignore`.** Sem código novo, mas um
   `git add -A` ou uma mudança no `.gitignore` publica o perfil.
3. **Fork privado do repositório.** Isola tudo, mas as correções do núcleo deixam de voltar (o mesmo
   motivo que descartou a opção 2 do ADR-004).

## Decisão

Opção 1. `PROFILES_DIR` passa a ser `_caminho("BRAIN_PROFILES_DIR", BASE_DIR / "profiles")`, como o vault.
Todos os pontos que montam o caminho do perfil passam a ler essa configuração. Um teste cobre o perfil
lido de um diretório externo, e outro cobre a recusa de um nome de perfil inválido nesse diretório.

## Consequências

- O repositório público segue só com `profiles/example/`.
- Quem roda uma instância pessoal define duas variáveis: `BRAIN_VAULT_DIR` e `BRAIN_PROFILES_DIR`.
- O teste do núcleo agnóstico (ADR-004) continua lendo os termos proibidos de variável de ambiente; a
  lista da instância pessoal fica no diretório privado.
