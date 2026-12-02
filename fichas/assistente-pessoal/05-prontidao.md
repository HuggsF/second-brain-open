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
    motivo: "Nada construído ainda; rastreio do núcleo e auditoria do OpenBot entram nas fases 1 e 2."
  seguranca:
    evidencia: fichas/assistente-pessoal/09-privacidade.md
  automacao:
    motivo: "Coletores agendados entram na fase 3."
  crescimento:
    motivo: "Não há plano de crescimento: atende uma pessoa."
  dependencias:
    motivo: "OpenBot da nightly-labs escolhido (ADR-002); a conexão MCP é provada na fase 2."
  lancamento:
    motivo: "Etapa de desenho; o plano por fases está em 10-execucao.md."
---
# Prontidão

A ficha está na etapa de desenho. Duas categorias têm evidência (arquitetura e privacidade); as outras
dependem das fases 1 a 3.
