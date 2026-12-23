# Orders Quality Lab

Projeto de estudo preparado com assistência de IA (Dot). Base fictícia e proposta didática; não representa trabalho profissional, experiência comprovada do estudante nem um teste de seleção fornecido por empresa.

## Problema
Um relatório comercial recebe CSVs de pedidos com datas inválidas, valores monetários inconsistentes, registros repetidos e alterações conflitantes. Antes de calcular indicadores, precisamos definir um contrato dos dados, tratar a qualidade e guardar uma versão auditável. O laboratório usa a biblioteca padrão do Python e SQLite.

## Executar
Python 3.10+ (sem dependências externas):
```sh
python -m unittest discover -s tests -v
python pipeline.py --input data/orders.csv --output out
```
Abra `out/dashboard.html` no navegador. Abra `out/kpis.csv` em Excel/Power BI ou use SQLite para examinar `out/orders.sqlite3`. `out/quality.csv` contém as rejeições. O CSV de entrada é fictício; não substitua por informações de clientes reais.

## Arquitetura e decisões
1. Leitura CSV com cabeçalho exato e validação de identificador, data, canal, status, valor positivo em BRL com precisão de centavos.
2. Duplicatas idênticas ficam com uma única linha aceita. Versões conflitantes válidas do mesmo pedido entram em quarentena, não são resolvidas por ordem de chegada. Linhas individualmente inválidas são registradas como inválidas; não participam da deduplicação.
3. Snapshot transacional em SQLite, com PK e CHECKs. Reexecutar a mesma entrada não multiplica registros.
4. SQL agrega mês e canal. Exportação CSV e relatório HTML offline; sem frontend externo, conta ou serviço pago.

## Dicionário de KPIs
- `order_count`: quantidade de pedidos únicos aceitos no mês/canal, qualquer status.
- `paid_count`: pedidos cujo status é pago.
- `paid_brl`: soma dos valores pagos; centavos inteiros na base.
- `refunded_brl`: soma dos pedidos marcados como reembolsados (não subtraída de pago, pois status são mutuamente exclusivos neste snapshot).
- `avg_paid_ticket_brl`: média monetária dos pedidos pagos; vazio se não há pagos.
- Rejeições são contadas separadamente. Não há série temporal de eventos de pagamento ou reembolso nem inferência de lucro/fluxo de caixa.

## Exercícios (implemente e explique)
- Adicione uma dimensão de produtos e um JOIN de categorias. Não permita duplicar linhas de fato devido à cardinalidade.
- Escreva um teste com reprocessamento de snapshot diferente para provar que a entrada antiga não fica residual.
- Construa um dashboard Power BI com filtros mensais e por canal e compare o total com uma consulta SQL.
- Separe pedidos de eventos de pagamento/reembolso para calcular receita líquida realista; documente as definições e a data de competência.
- Adicione relatório de qualidade por motivo e previsibilidade, com teste para conflito entre duas entradas válidas.
