-- Extraido literal de scripts/contrastes.py (linea 29). DuckDB 2.0. {...} = parametro que pone el guion.
SELECT sum(usd) FROM read_parquet('{...}/histograma/bolsa=binance/mercado=perpetuo/simbolo=BTC/mes=2024-*/datos.parquet') WHERE tipo = 'ejecucion'
