-- Extraido literal de scripts/w1_conciliacion.py (linea 57). DuckDB 2.0. {...} = parametro que pone el guion.
CREATE TABLE bv AS SELECT * FROM (SELECT unnest($1) t, unnest($2) c, unnest($3) v, unnest($4) tb)
