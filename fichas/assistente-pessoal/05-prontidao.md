---
secao: 5
origem: Checklist de lançamento do livro de SRE do Google
aplica: sim
categorias:
  arquitetura:
    evidencia: fichas/assistente-pessoal/03-arquitetura.md
  maquinas:
    motivo: "VPS KVM 2 da Hostinger provisionada em 2026-12-02 (ADR-004); preparo feito por script entregue à pessoa."
  volume:
    motivo: "Uso de uma pessoa; sem medição até a fase 3."
  confiabilidade:
    motivo: "Nada construído ainda; o servidor MCP herda o circuit breaker do núcleo na fase 1."
  monitoramento:
    motivo: "Nada construído ainda; rastreio do núcleo entra na fase 1 e o do painel na fase 2."
  seguranca:
    evidencia: fichas/assistente-pessoal/09-privacidade.md
  automacao:
    motivo: "Coletores agendados entram na fase 3."
  crescimento:
    motivo: "Não há plano de crescimento: atende uma pessoa."
  dependencias:
    motivo: "Painel próprio com AG-UI e Claude Agent SDK (ADR-005); dependências entram na fase 2."
  lancamento:
    motivo: "Etapa de desenho; o plano por fases está em 10-execucao.md."
---
# Prontidão

A ficha está na etapa de desenho. Duas categorias têm evidência (arquitetura e privacidade); as outras
dependem das fases 1 a 3.

A política de autonomia (ADR-008) aprova sozinha só a triagem de baixo risco; o resto espera o mantenedor.
