-- Extraido literal de scripts/contrastes.py (linea 27). DuckDB 2.0. {...} = parametro que pone el guion.
SELECT count(*), sum(usd), count(DISTINCT (ts_ms // 86400000)) FROM read_parquet('
