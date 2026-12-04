# Custo: orçamento que avisa antes

## Propósito

Responde "quanto gastei, quanto vou gastar e com o quê?". É o único lugar que mostra o teto da cadeia
paga (chat, triagem e agentes). Só o mantenedor vê.

## Hoje

- Estado do orçamento, gasto de hoje e do mês contra o limite e o restante.
- Gráfico de 30 dias de gasto diário.
- Tabelas por demanda e por agente (hoje), cada uma com o teto.
- Ao passar do limite, a cadeia para de chamar a nuvem (só local).

## Estudo de mercado (04/12)

| Produto | Padrão | Fonte |
|---|---|---|
| OpenRouter | Custo em cada resposta; limite por chave com restante e reinício diário, semanal ou mensal | https://openrouter.ai/docs/guides/guides/usage-accounting · https://openrouter.ai/docs/api-reference/limits |
| Langfuse | Custo por modelo, ao longo do tempo e por caso de uso; alerta ao cruzar limite | https://langfuse.com/docs/model-usage-and-cost |
| Helicone | Propriedades na chamada agrupam o custo por recurso ou por ticket | https://docs.helicone.ai/features/advanced-usage/custom-properties |
| LiteLLM | Orçamento por chave com duração; gasto consultável por chave | https://docs.litellm.ai/docs/proxy/virtual_keys |
| Portkey | Limite em dólar com limiar de aviso antes do corte | https://portkey.ai/docs/product/ai-gateway/virtual-keys/budget-limits |

Não abertos: os painéis de OpenAI, Anthropic e Vercel (exigem login).

Leitura: o que falta aqui não é mais quebra de gasto (por demanda e agente já existe), é aviso antes do
corte e uma previsão, mais o custo por resultado.

## Feature e requisitos

**$1. Aviso a 80%.** Ao cruzar 80% do limite do dia ou do mês, o painel mostra uma faixa âmbar e uma
mensagem vai pelo Telegram uma vez por janela.
- Aceite: gasto de 0,41 com limite 0,50 mostra o aviso e manda uma única mensagem no dia; a segunda
  chamada no mesmo dia não manda outra.

**$2. Projeção de fim de mês.** Gasto do mês mais a média dos últimos 7 dias vezes os dias restantes,
ao lado do limite mensal, em âmbar se passar do limite.
- Aceite: com 7 dias de 0,10 e 20 dias restantes, a projeção soma 2,00 ao gasto atual. Teste da função
  pura com mês sem histórico (mostra "sem dados").

**$3. Gasto por modelo e custo por demanda concluída.** Tabela por modelo e o número "US$ por demanda
em Feito" no mês.
- Aceite: com duas demandas concluídas e 0,30 atribuídos a elas, mostra 0,15. Gasto sem demanda aparece
  como linha "sem demanda", nunca some.

**$4. Dia fora do normal.** No gráfico, o dia com gasto maior que 3 vezes a mediana dos 14 anteriores
ganha destaque.
- Aceite: série com mediana 0,05 e um dia de 0,20 destaca só esse dia.

## Métricas

- Nenhum corte de orçamento sem aviso antes (\$1).
- Erro da projeção menor que 20% no dia 15 (\$2).
- 100% do gasto atribuído a demanda ou agente, ou visível como "sem demanda" (\$3).
- No máximo um destaque falso por mês (\$4).

## Roadmap da tela

Onda 1: \$1 e \$2. Onda 2: \$3. Onda 3: \$4.

## O que não copiar

Hierarquia de times e chaves virtuais, aumento temporário de orçamento, painéis configuráveis, detecção
de anomalia por modelo estatístico, limites por token ou semanais, colunas separadas de cache e
raciocínio na tela.
