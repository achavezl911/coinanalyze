-- Extraido literal de scripts/w1_conciliacion.py (linea 58). DuckDB 2.0. {...} = parametro que pone el guion.
CREATE TABLE prod AS SELECT epoch(ts)::BIGINT t, close c, volume v, buy_volume tb FROM ohlcv WHERE symbol='BTCUSDT_PERP.A' AND "interval"='1min'
