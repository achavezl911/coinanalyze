-- CER-1 · los minutos del order-flow que dicen 60 s y suman menos que la vela de su bolsa, desde el 2026-11-11. Solo lee.
-- Sale en el formato de la lista de coin-op repone-cinta y bordes-cinta (--recibe): su cabecera y venue<tab>AAAA-MM-DDTHH:MM (UTC), uno por
-- linea, sin monedas.
--   psql -XAtq -f tools/minutos_cortos.sql > lista.tsv
-- Primero va a bordes-cinta (con --lista): compara cada minuto con el fichero publico y baja el corto; despues, a repone-cinta.
--
-- QUE BOLSAS. En la base solo hay velas de los futuros de Binance (`ohlcv`: BTC, ETH y SOL contra USDT; las hace el proveedor con los
-- aggTrades, los mismos que oye orderflow). De las otras ocho no hay vela con que comparar, y no salir aqui no dice que esten enteras: las que
-- publican fichero las juzga bordes-cinta --todo.
-- EL UMBRAL. En la muestra del 2026-12-07 al 14, de 30.084 minutos de 60 s, tres quedan por debajo de la vela en mas de un 0,1 %, y los tres en
-- mas de un 4 %; entre medias no hay ninguno. Cuando es la vela la que trae de menos (el proveedor pierde operaciones) no sale nada.
-- El de hace menos de 3 h no se mira: su total aun puede no estar sumado (orderflow_minuto se escribe una vez por hora).
-- POR DIAS. Una consulta por dia, con sus dos fechas escritas: asi va por la clave de las tres tablas (menos de 0,1 s el dia en produccion). En
-- una sola, el planificador leia entera orderflow_cobertura (1,3 millones de filas).
BEGIN READ ONLY;
SET LOCAL statement_timeout = '10s';
SET LOCAL jit = off;
SELECT E'venue\tminuto';
SELECT format($dia$
SELECT DISTINCT c.venue || E'\t' || to_char(c.ts AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI')
  FROM orderflow_cobertura c
  JOIN ohlcv o ON o.symbol = c.symbol || 'USDT_PERP.A' AND o.interval = '1min' AND o.ts = c.ts AND o.ts >= %1$L AND o.ts < %2$L
  LEFT JOIN orderflow_minuto m ON m.symbol = c.symbol AND m.ts = c.ts AND m.venue = c.venue AND m.ts >= %1$L AND m.ts < %2$L
 WHERE c.symbol IN ('BTC', 'ETH', 'SOL') AND c.venue = 'binance_usdm' AND c.ts >= %1$L AND c.ts < %2$L AND c.segundos = 60 AND c.definitivo
   AND (m.ts IS NOT NULL OR c.operaciones = 0)  -- con operaciones y sin total: su hora no se ha sumado, no se sabe
   AND coalesce(m.compra_base + m.venta_base, 0)::float8 < o.volume * 0.999
 ORDER BY 1$dia$, d, least(d + interval '1 day', now() - interval '3 hours'))
  FROM generate_series('2026-11-11T00:00Z'::timestamptz, now() - interval '3 hours', interval '1 day') d
\gexec
COMMIT;
