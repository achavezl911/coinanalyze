-- Extraido literal de scripts/w1_conciliacion.py (linea 70). DuckDB 2.0. {...} = parametro que pone el guion.
SELECT (SELECT count(*) FROM pub), (SELECT max(t) FROM pub), count(*), round(100.0*avg(CASE WHEN abs(p.c-o.c) < 1e-9 THEN 1 ELSE 0 END),3),
        round(100.0*sum(o.v)/sum(p.v),3), round(100.0*sum(o.tb)/sum(p.tb),3) FROM pub p JOIN {...} o USING(t) WHERE p.c IS NOT NULL
