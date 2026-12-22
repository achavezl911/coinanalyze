-- T51 · la misma pregunta de la rejilla simulada, con operaciones de verdad. SOLO LECTURA y SOLO AGREGADOS.
-- Lo corre el operador en produccion:  psql -X -v ON_ERROR_STOP=1 -f operaciones.sql
-- No sale ninguna operacion suelta: cada fila junta 5 o mas; las celdas con menos no aparecen (la columna
-- «escondidas» de la fila TOTAL dice cuantas operaciones no se pudieron usar).
--
-- De donde sale cada cosa:
--   entrada    el identificador de la vida, «simbolo:lado:milisegundos» (app/bot/bybit.py, aperturas). bot_operacion
--              tiene columnas abierta y lado, pero el bot no las escribe (app/bot/servicio.py, _registra_cierres).
--   resultado  la ULTIMA fila 'cierre' de bot_evaluacion (puede haber correcciones) entre el nominal de sus ordenes
--              en bot_operacion. Es el de la bolsa: comisiones dentro, funding fuera.
--   contexto   velas de 4 h de ohlcv ya CERRADAS al entrar: es lo unico con historia larga (1 min y 5 min duran 14 dias).
--              tendencia = la regla de app/scalp_logic.py:941 confirmada dos velas seguidas.
--              volatilidad = recorrido de las 6 ultimas velas contra los 365 dias anteriores. OJO: es un sustituto del
--              tercil del informe, que sale de un modelo con velas de 1 min.
--   quien empuja, rango y maximo en contra NO se pueden reconstruir para operaciones viejas: hay que guardarlos al entrar.
BEGIN TRANSACTION READ ONLY;
SET LOCAL TimeZone = 'UTC';
SET LOCAL statement_timeout = '120s';

WITH cierre AS (
    SELECT DISTINCT ON (posicion) posicion, pnl_usd, detalle->'ordenes' AS ordenes
    FROM bot_evaluacion WHERE tipo = 'cierre' ORDER BY posicion, ts DESC
), op AS (
    SELECT c.posicion, split_part(c.posicion, ':', 1) AS symbol,
           CASE split_part(c.posicion, ':', 2) WHEN 'Buy' THEN 1 WHEN 'Sell' THEN -1 END AS lado,
           to_timestamp(split_part(c.posicion, ':', 3)::bigint / 1000.0) AS entra,
           o.sale, 1e4 * c.pnl_usd / nullif(o.nominal, 0) AS pb
    FROM cierre c
    LEFT JOIN LATERAL (SELECT max(b.cerrada) AS sale, sum(b.cantidad * b.entrada) AS nominal, count(*) AS n
                       FROM bot_operacion b
                       WHERE b.orden IN (SELECT jsonb_array_elements_text(CASE jsonb_typeof(c.ordenes) WHEN 'array' THEN c.ordenes END))) o ON true
    WHERE split_part(c.posicion, ':', 3) ~ '^\d+$'
), v AS (
    SELECT symbol, ts, ts + interval '4 hours' AS cierra, high, low,
           row_number() OVER w AS n,
           high > max(high) OVER (w ROWS BETWEEN 3 PRECEDING AND 1 PRECEDING)
               AND high >= max(high) OVER (w ROWS BETWEEN 1 FOLLOWING AND 3 FOLLOWING)
               AND lead(high, 3) OVER w IS NOT NULL AND lag(high, 3) OVER w IS NOT NULL AS es_max,
           low < min(low) OVER (w ROWS BETWEEN 3 PRECEDING AND 1 PRECEDING)
               AND low <= min(low) OVER (w ROWS BETWEEN 1 FOLLOWING AND 3 FOLLOWING)
               AND lead(low, 3) OVER w IS NOT NULL AND lag(low, 3) OVER w IS NOT NULL AS es_min,
           sum(ln(high / low) ^ 2) OVER (w ROWS BETWEEN 5 PRECEDING AND CURRENT ROW) AS recorrido
    FROM ohlcv WHERE interval = '4hour' AND symbol IN ('BTCUSDT_PERP.A', 'ETHUSDT_PERP.A', 'SOLUSDT_PERP.A')
    WINDOW w AS (PARTITION BY symbol ORDER BY ts)
), k AS (   -- cuantos maximos y minimos hay CONFIRMADOS (tres velas despues) al cierre de cada vela
    SELECT *, count(*) FILTER (WHERE sabe_max) OVER w AS n_max, count(*) FILTER (WHERE sabe_min) OVER w AS n_min
    FROM (SELECT *, lag(es_max, 3) OVER w AS sabe_max, lag(es_min, 3) OVER w AS sabe_min FROM v
          WINDOW w AS (PARTITION BY symbol ORDER BY ts)) z
    WINDOW w AS (PARTITION BY symbol ORDER BY ts)
), mx AS (SELECT symbol, high, row_number() OVER (PARTITION BY symbol ORDER BY ts) AS i FROM v WHERE es_max
), mn AS (SELECT symbol, low, row_number() OVER (PARTITION BY symbol ORDER BY ts) AS i FROM v WHERE es_min
), patron AS (
    SELECT k.symbol, k.ts, k.cierra, k.n, k.recorrido,
           CASE WHEN a.high > a0.high AND b.low > b0.low THEN 1 WHEN a.high < a0.high AND b.low < b0.low THEN -1 ELSE 0 END AS pat
    FROM k
    LEFT JOIN mx a ON a.symbol = k.symbol AND a.i = k.n_max
    LEFT JOIN mx a0 ON a0.symbol = k.symbol AND a0.i = k.n_max - 1
    LEFT JOIN mn b ON b.symbol = k.symbol AND b.i = k.n_min
    LEFT JOIN mn b0 ON b0.symbol = k.symbol AND b0.i = k.n_min - 1
), estado AS (
    SELECT symbol, cierra, pat FROM (SELECT *, lag(pat) OVER (PARTITION BY symbol ORDER BY ts) AS antes FROM patron) z WHERE pat <> 0 AND pat = antes
), ctx AS (
    SELECT op.*, t.pat, r.puesto, extract(epoch FROM op.sale - op.entra) / 3600 AS horas,
           op.entra AT TIME ZONE 'America/New_York' AS ny
    FROM op
    LEFT JOIN LATERAL (SELECT pat FROM estado e WHERE e.symbol = op.symbol || '_PERP.A' AND e.cierra <= op.entra ORDER BY e.cierra DESC LIMIT 1) t ON true
    LEFT JOIN LATERAL (
        SELECT CASE WHEN count(*) >= 1000 THEN avg((q.recorrido < u.recorrido)::int) END AS puesto
        FROM (SELECT n, recorrido FROM patron p WHERE p.symbol = op.symbol || '_PERP.A' AND p.cierra <= op.entra ORDER BY p.cierra DESC LIMIT 1) u
        JOIN patron q ON q.symbol = op.symbol || '_PERP.A' AND q.n BETWEEN u.n - 2190 AND u.n - 1) r ON true
), f AS (
    SELECT pb, horas, symbol AS moneda, CASE lado WHEN 1 THEN 'largo' ELSE 'corto' END AS lado,
           CASE WHEN pat IS NULL THEN 'sin tendencia' WHEN pat = lado THEN 'a favor' ELSE 'en contra' END AS tendencia,
           CASE WHEN puesto IS NULL THEN 'sin historia' WHEN puesto < 1 / 3.0 THEN 'tranquilo' WHEN puesto < 2 / 3.0 THEN 'medio' ELSE 'movido' END AS volatilidad,
           CASE WHEN extract(isodow FROM entra) >= 6 THEN 'finde' WHEN ny::time >= '09:30' AND ny::time < '16:00' THEN 'eeuu'
                WHEN extract(hour FROM entra) BETWEEN 6 AND 11 THEN 'madrugada' ELSE 'resto' END AS sesion
    FROM ctx WHERE lado IS NOT NULL
)
SELECT CASE WHEN grouping(moneda) = 0 THEN 'moneda' WHEN grouping(lado) = 0 THEN 'lado' WHEN grouping(tendencia) = 0 THEN 'tendencia'
            WHEN grouping(volatilidad) = 0 THEN 'volatilidad' WHEN grouping(sesion) = 0 THEN 'sesion' ELSE 'TOTAL' END AS corte,
       coalesce(moneda, lado, tendencia, volatilidad, sesion, 'todo') AS celda,
       count(pb) AS n, count(*) - count(pb) AS escondidas,
       round(avg((pb > 0)::int) FILTER (WHERE pb IS NOT NULL), 3) AS ganan,
       round(avg(pb)::numeric, 1) AS neto_pb, round(stddev_samp(pb)::numeric, 1) AS desv_pb,
       round((1.96 * stddev_samp(pb) / sqrt(count(pb)))::numeric, 1) AS mas_menos_pb,
       round(percentile_cont(0.5) WITHIN GROUP (ORDER BY horas)::numeric, 1) AS horas_mediana,
       ceil(2 * 7.849 * var_samp(pb) / 25 ^ 2) AS n_por_celda_para_separar_25_pb
FROM f
GROUP BY GROUPING SETS ((), (moneda), (lado), (tendencia), (volatilidad), (sesion))
HAVING count(pb) >= 5
ORDER BY 1, 2;
ROLLBACK;
