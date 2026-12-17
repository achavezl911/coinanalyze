-- Extraido literal de scripts/contrastes.py (linea 30). DuckDB 2.0. {...} = parametro que pone el guion.
SELECT sum(volumen_usd), count(*) FROM read_parquet('{...}/velas_1h/bolsa=binance/mercado=perpetuo/simbolo=BTC/mes=2024-*/datos.parquet')
