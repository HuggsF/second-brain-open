---
secao: 9
origem: LGPD, art. 38
aplica: sim
---
# Privacidade

## Dados pessoais tratados

| Dado | Titular | Origem | Onde fica |
|---|---|---|---|
| Mensagens escritas pela pessoa | a própria pessoa | instância local do WhatsApp | propostas no vault privado, mascaradas |
| Nome e contato de recrutadores | terceiros | conversas e vagas | nota da vaga, só o necessário para retomar o contato |
| Vagas, candidaturas, entrevistas | a própria pessoa | buscas e conversas | vault privado |
| Histórias de trabalho | a própria pessoa e o empregador | dailies e decisões | vault privado, classificadas e sem nomes |
| Conversas com os assistentes | a própria pessoa | painel | backend do HuggsOS na VPS |

## Riscos e salvaguardas

- **Mensagem de terceiro guardada.** Coletor só de mensagens próprias; teste com amostra fictícia (ADR-003).
- **Assunto sensível da pessoa (saúde, finanças, família).** Proposta revisada antes de virar nota; o que
  não for útil ao assistente é recusado.
- **Envio a provedor de modelo.** Só provedores da cadeia do perfil com retenção zero e sem coleta para
  treino declarados em `extra.provider`, como no perfil de exemplo.
- **Dado do empregador.** Fora do vault pessoal, exceto as histórias já classificadas (ADR-001).
- **Exposição do painel.** Loopback e autenticação; nunca escutar em `0.0.0.0`.
- **Direito de apagar.** A pessoa pode apagar qualquer nota ou proposta; o índice é reconstruído pelo `sync`.
