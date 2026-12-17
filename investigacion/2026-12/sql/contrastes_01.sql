-- Extraido literal de scripts/contrastes.py (linea 17). DuckDB 2.0. {...} = parametro que pone el guion.
CREATE TABLE r_{...} AS SELECT t, ln(c / c_prev) r FROM (
            SELECT epoch(ts)::BIGINT t, cierre c, lag(cierre) OVER (ORDER BY ts) c_prev, lag(epoch(ts)::BIGINT) OVER (ORDER BY ts) t_prev
            FROM read_parquet('{...}/velas_1m/bolsa={...}/mercado=perpetuo/simbolo=BTC/mes=202[45]-*/datos.parquet')
            WHERE ts >= TIMESTAMPTZ '2023-12-31 23:00:00+00' AND ts < TIMESTAMPTZ '2025-07-01 00:10:00+00')
            WHERE c IS NOT NULL AND c_prev IS NOT NULL AND t - t_prev = 60
