-- Extraido literal de scripts/contrastes.py (linea 17). DuckDB 2.0. {...} = parametro que pone el guion.
AS SELECT t, ln(c / c_prev) r FROM (
            SELECT epoch(ts)::BIGINT t, cierre c, lag(cierre) OVER (ORDER BY ts) c_prev, lag(epoch(ts)::BIGINT) OVER (ORDER BY ts) t_prev
            FROM read_parquet('
