-- Extraido literal de scripts/contrastes.py (linea 22). DuckDB 2.0. {...} = parametro que pone el guion.
SELECT count(*), round(corr(x.r, a.r), 5), round(corr(x.r, b.r), 5), round(corr(x.r, c.r), 5)
        FROM r_binance x JOIN r_bybit a ON a.t = x.t - 60 JOIN r_bybit b ON b.t = x.t JOIN r_bybit c ON c.t = x.t + 60
        WHERE x.t >= epoch(TIMESTAMPTZ '2024-01-01 00:00:00+00') AND x.t < epoch(TIMESTAMPTZ '2025-07-01 00:00:00+00')
