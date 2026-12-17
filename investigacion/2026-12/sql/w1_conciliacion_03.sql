-- Extraido literal de scripts/w1_conciliacion.py (linea 67). DuckDB 2.0. {...} = parametro que pone el guion.
CREATE TABLE pub AS SELECT epoch(ts)::BIGINT t, cierre c, volumen_base v, compra_base tb, cobertura FROM
  read_parquet('/datos/derivados/v2/velas_1m/bolsa=binance/mercado=perpetuo/simbolo=BTC/mes=2026-*/datos.parquet') WHERE ts >= TIMESTAMPTZ '2026-08-18 00:00:00+00'
