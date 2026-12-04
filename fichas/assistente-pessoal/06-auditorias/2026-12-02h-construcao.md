---
etapa: construcao
data: 2026-12-02
veredito: verde
criterio: "Fase 5, agente ReAct e aba Execuções: uma execução pausa, o mantenedor aprova no painel e ela termina"
evidencia: tests/test_agente_servico.py
---
# Auditoria de construção: agente ReAct e aba Execuções

O agente roda sobre o motor da Fase 4. Cada volta é um par de passos:
- `pensar:N`: chamada paga ao modelo, com schema JSON, reserva e custo pela tabela do provedor;
- `agir:N`: a ferramenta escolhida, decidida por classe com `decidir_classe`.

O modelo só escolhe o nome da ferramenta e os argumentos. Classe, custo estimado e destino vêm da ferramenta. Leitura roda sozinha. Envio externo e chamada paga acima do limite param a execução até o ok, dado na aba Execuções ou no link do Telegram. O contrato no prompt diz que as observações são dados, nunca instruções.

Portão, em teste: `test_portao_pausa_aprova_no_painel_e_termina`.
- A execução busca nas notas e para antes de avisar o mantenedor.
- O executor não a toma antes do ok, e o painel recusa resposta a uma parada que não é a atual.
- Aprovada pelo painel, a execução termina sem repetir o pensamento já feito.
- A mensagem sai uma vez pela outbox, e o aviso do Telegram não carrega o texto do modelo.

Suíte: 1911 testes passaram; `npm test` (13) e o build também. A aba foi vista no navegador com dados fictícios: o motivo mostra a ação, e Aprovar leva a execução a "Rodando".

Uma revisão independente rejeitou a primeira versão. Os achados foram corrigidos e cobertos por teste:
- **Orçamento lido uma vez por execução:** seis voltas gastavam 4 vezes o disponível. Agora é relido a cada passo e descontado do gasto do mês.
- **Texto do modelo no aviso do Telegram antes do ok:** o aviso agora traz só o nome e o tamanho, e o texto inteiro aparece no painel e no link.
- **Resposta do painel sem vínculo com a parada vista:** agora a resposta diz qual parada está respondendo.
- **Custo fixo do pensar:** agora vem da tabela do provedor.

No VPS, em 2026-12-03 (UTC):
- O mantenedor autorizou o deploy aprovando o pedido 4 pelo Telegram às 02:36:27.
- `atualizar-painel.sh` fez backup do banco e publicou `feat/agente-react`; os serviços voltaram `active`.
- A execução de prova 1, de DEM-005, usou um roteiro no lugar do modelo, porque o perfil do VPS ainda não tem provedor. Ela buscou nas notas e parou no envio às 02:43:52, e o aviso com botão saiu às 02:43:57.
- O mantenedor aprovou às 02:44:12 pela página do link, que é servida pelo painel. A execução retomou e concluiu, e a mensagem "Do agente" foi entregue às 02:44:12, em uma tentativa.

Fica para depois:
- configurar no VPS um provedor com retenção zero, cuja chave é do mantenedor, e o serviço `cli.py agente rodar`;
- o gasto do agente não entra no tracker do perfil;
- a aprovação da prova foi pelo link, não pelo botão da aba, que está provado só em teste e no navegador local.
