-- Extraido literal de scripts/w1_conciliacion.py (linea 60). DuckDB 2.0. {...} = parametro que pone el guion.
SELECT (SELECT count(*) FROM bv WHERE t >= epoch(TIMESTAMPTZ '{...} 00:00:00+00') AND t < epoch(TIMESTAMPTZ '{...} 00:00:00+00')),
        count(*), round(100.0*avg(CASE WHEN abs(p.c-bv.c) < 1e-9 THEN 1 ELSE 0 END),3), round(100.0*sum(p.v)/sum(bv.v),2), round(100.0*sum(p.tb)/sum(bv.tb),2),
        round(100.0*avg(CASE WHEN abs(p.v-bv.v) <= 1e-6*bv.v THEN 1 ELSE 0 END),2)
        FROM prod p JOIN bv USING(t) WHERE t >= epoch(TIMESTAMPTZ '{...} 00:00:00+00') AND t < epoch(TIMESTAMPTZ '{...} 00:00:00+00')
