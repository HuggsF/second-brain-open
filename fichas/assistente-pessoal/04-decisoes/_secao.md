---
secao: 4
origem: MADR mínimo
aplica: sim
---
# Decisões

| ADR | Decisão | Status |
|---|---|---|
| [ADR-001](ADR-001-instancia-pessoal-fora-da-empresa.md) | O assistente é uma instância pessoal deste núcleo, fora de qualquer sistema de empregador | proposto |
| [ADR-002](ADR-002-openbot-como-painel.md) | OpenBot da nightly-labs como painel; o cérebro servido por MCP | substituído pelo ADR-005 |
| [ADR-003](ADR-003-coletores-so-propoem.md) | Coletores só propõem; nada vira nota sem revisão | proposto |
| [ADR-004](ADR-004-hospedagem-vps-atras-da-cloudflare.md) | VPS própria atrás de Cloudflare Tunnel e Access | aceito |
| [ADR-005](ADR-005-painel-proprio-com-ag-ui.md) | Um cérebro, duas telas: OpenBot para conversa, HuggsOS como painel próprio | aceito |
| [ADR-006](ADR-006-confirmacao-pelo-whatsapp.md) | Confirmação de demanda por link de uso único avisado ao próprio mantenedor | canal substituído pelo ADR-007 |
| [ADR-007](ADR-007-confirmacao-pelo-telegram.md) | O aviso de confirmação vai por um bot do Telegram do próprio mantenedor | aceito |
| [ADR-008](ADR-008-politica-de-autonomia.md) | A política de autonomia aprova sozinha a triagem de baixo risco; o resto vai ao mantenedor | proposto |
| [ADR-009](ADR-009-diario-recebe-demandas-sem-zdr.md) | O Diário pode ver demandas e dados pessoais mesmo sem ZDR | aceito |
| [ADR-010](ADR-010-painel-com-seis-telas.md) | O painel fica com seis telas, cada uma com feature e roadmap em `docs/painel/` | aceito |
| [ADR-012](ADR-012-esteira-como-sessao-do-claude-code.md) | O Esteira roda como sessão do Claude Code, e o orquestrador pode mandar demanda a ele | proposto |
