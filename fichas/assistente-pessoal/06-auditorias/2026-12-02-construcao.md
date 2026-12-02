---
etapa: construcao
data: 2026-12-02
veredito: verde
criterio: "Fase 0: CA1 — perfil e vault lidos de um diretório externo, sem nada novo no repositório"
evidencia: tests/test_perfis_fora_do_repositorio.py
---
# Auditoria de construção: fase 0

`BRAIN_PROFILES_DIR` entrou em `config.py`, `core/local_tasks/profile.py` e `core/geracao/ligacao.py`
(ADR-008 do second-brain-open). Oito testes novos cobrem o padrão, a variável vazia, os caminhos relativo e
absoluto, a leitura do perfil externo, a recusa de nome inválido e o catálogo de produtos. Suíte completa:
1752 passaram. Conferência manual do CA1: com perfil, vault e índice num diretório temporário, `cli.py
sync` terminou sem falhas, `cli.py status` leu o vault de lá e `git status` não mostrou arquivo de
execução novo.
