-- Extraido literal de scripts/contrastes.py (linea 27). DuckDB 2.0. {...} = parametro que pone el guion.
SELECT count(*), sum(usd), count(DISTINCT (ts_ms // 86400000)) FROM read_parquet('{...}/grandes/bolsa=binance/mercado=perpetuo/simbolo=BTC/mes=2024-*/datos.parquet')
        WHERE tipo = 'ejecucion' AND usd >= 1000000
