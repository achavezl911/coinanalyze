"""Los 18 textos SQL que escribian market_feed_health, market_feed_health_shard, liquidations_realtime,
bot_estado, bot_evento y orderflow_* desde dos modulos en 7da53970, copiados de `git show 7da53970:<fichero>`
(fichero:lineas en el comentario). Los armados (INSERTA_SQL de restaura_liq, DESMARCA_SQL), ya evaluados.
"""

# app/db.py:597-610 (mark_feed_connected)
MFH_CONECTADO_SQL = "\n        INSERT INTO market_feed_health(\n          feed, exchange, status, healthy_since, updated_at, detail\n        ) VALUES($1, $2, 'ok', now(), now(), $3)\n        ON CONFLICT (feed, exchange) DO UPDATE\n          SET status = 'ok',\n              healthy_since = CASE\n                WHEN market_feed_health.status = 'ok'\n                  THEN market_feed_health.healthy_since\n                ELSE now()\n              END,\n              updated_at = now(),\n              detail = EXCLUDED.detail\n        "

# app/db.py:626-638 (_mark_feed_unhealthy)
MFH_NO_SANO_SQL = '\n        INSERT INTO market_feed_health(\n          feed, exchange, status, last_loss_at, updated_at, detail\n        ) VALUES($1, $2, $3, CASE WHEN $5 THEN now() END, now(), $4)\n        ON CONFLICT (feed, exchange) DO UPDATE\n          SET status = EXCLUDED.status,\n              last_loss_at = CASE\n                WHEN $5 THEN now()\n                ELSE market_feed_health.last_loss_at\n              END,\n              updated_at = now(),\n              detail = EXCLUDED.detail\n        '

# app/db.py:689-713 (_mark_feed_shard_health, el shard)
MFH_SHARD_SQL = "\n            INSERT INTO market_feed_health_shard(\n              feed, exchange, shard_index, shard_count, status,\n              healthy_since, last_loss_at, updated_at, detail\n            ) VALUES(\n              $1, $2, $3, $4, $5,\n              CASE WHEN $5='ok' THEN now() END,\n              CASE WHEN $7 THEN now() END,\n              now(), $6\n            )\n            ON CONFLICT(feed, exchange, shard_index, shard_count) DO UPDATE SET\n              status=EXCLUDED.status,\n              healthy_since=CASE\n                WHEN EXCLUDED.status='ok' AND market_feed_health_shard.status='ok'\n                  THEN market_feed_health_shard.healthy_since\n                WHEN EXCLUDED.status='ok' THEN now()\n                ELSE market_feed_health_shard.healthy_since\n              END,\n              last_loss_at=CASE\n                WHEN $7 THEN now()\n                ELSE market_feed_health_shard.last_loss_at\n              END,\n              updated_at=now(),\n              detail=EXCLUDED.detail\n            "

# app/db.py:723-778 (_mark_feed_shard_health, el agregado)
MFH_AGREGADO_SQL = "\n            WITH aggregate AS (\n              SELECT\n                COUNT(*)::int AS observed_shards,\n                bool_or(status='error') AS has_error,\n                bool_or(status='degraded') AS has_degraded,\n                bool_and(status='ok') AS all_ok,\n                MAX(healthy_since) AS healthy_since,\n                MAX(last_loss_at) AS last_loss_at,\n                MIN(updated_at) AS updated_at,\n                left(\n                  string_agg(\n                    'shard_' || shard_index || '=' || status || ':' || COALESCE(detail,''),\n                    ';' ORDER BY shard_index\n                  ),\n                  500\n                ) AS detail\n              FROM market_feed_health_shard\n              WHERE feed=$1 AND exchange=$2 AND shard_count=$3\n                AND shard_index=ANY($4::integer[])\n            )\n            INSERT INTO market_feed_health(\n              feed, exchange, status, healthy_since, last_loss_at, updated_at, detail\n            )\n            SELECT\n              $1,\n              $2,\n              CASE\n                WHEN has_error THEN 'error'\n                WHEN observed_shards <> cardinality($4::integer[]) THEN 'degraded'\n                WHEN has_degraded THEN 'degraded'\n                ELSE 'ok'\n              END,\n              CASE\n                WHEN observed_shards = cardinality($4::integer[]) AND all_ok\n                  THEN healthy_since\n              END,\n              last_loss_at,\n              COALESCE(updated_at, now()),\n              CASE\n                WHEN observed_shards <> cardinality($4::integer[])\n                  THEN left(\n                    'missing shard health: expected=' || cardinality($4::integer[]) ||\n                    ',observed=' || observed_shards,\n                    500\n                  )\n                ELSE detail\n              END\n            FROM aggregate\n            ON CONFLICT(feed, exchange) DO UPDATE SET\n              status=EXCLUDED.status,\n              healthy_since=EXCLUDED.healthy_since,\n              last_loss_at=EXCLUDED.last_loss_at,\n              updated_at=EXCLUDED.updated_at,\n              detail=EXCLUDED.detail\n            "

# app/scalp_collector.py:716-717 (_restore_liquidation_heartbeat, el shard)
MFH_LATIDO_SHARD_SQL = "UPDATE market_feed_health_shard SET updated_at=$4 WHERE feed='liquidations' AND exchange=$1 AND shard_index=$2 AND shard_count=$3"

# app/scalp_collector.py:725-728 (_restore_liquidation_heartbeat, el agregado)
MFH_LATIDO_AGREGADO_SQL = "UPDATE market_feed_health SET updated_at=COALESCE((  SELECT MIN(updated_at) FROM market_feed_health_shard   WHERE feed='liquidations' AND exchange=$1 AND shard_count=$2 AND shard_index=ANY($3::integer[])), updated_at) WHERE feed='liquidations' AND exchange=$1"

# app/bot/servicio.py:472-473 (Bot.evento)
BOT_EVENTO_SQL = 'INSERT INTO bot_evento (tipo, symbol, minuto, lado, clase, enviada, detalle) VALUES ($1, $2, to_timestamp($3::bigint * 60), $4, $5, $6, $7::jsonb) ON CONFLICT DO NOTHING'

# app/bot/servicio.py:604-608 (Bot.latido)
BOT_LATIDO_SQL = "INSERT INTO bot_estado (clave, ts, estado) VALUES ('bot', now(), $1::jsonb) ON CONFLICT (clave) DO UPDATE SET ts = excluded.ts, estado = CASE WHEN $2 THEN excluded.estado WHEN jsonb_typeof(bot_estado.estado) <> 'object' THEN bot_estado.estado ELSE excluded.estado || (SELECT coalesce(jsonb_object_agg(k, v), '{}'::jsonb) FROM jsonb_each(bot_estado.estado) j(k, v) WHERE k = ANY($3::text[])) END"

# app/bot/vigia.py:775-775 (pasada, el aviso)
BOT_EVENTO_VIGIA_SQL = "INSERT INTO bot_evento (tipo, enviada, detalle) VALUES ('vigia', true, $1::jsonb)"

# app/bot/vigia.py:788-789 (pasada, el latido)
BOT_ESTADO_VIGIA_SQL = "INSERT INTO bot_estado (clave, ts, estado) VALUES ('vigia', $1, $2::jsonb) ON CONFLICT (clave) DO UPDATE SET ts = excluded.ts, estado = excluded.estado"

# app/scalp_collector.py:76-80 (LIQUIDATION_INSERT_SQL; flush_liquidations)
LIQ_COLECTOR_SQL = '\nINSERT INTO liquidations_realtime(ts,symbol,exchange,side,notional_usd,price,qty,event_id,avg_price)\nVALUES($1,$2,$3,$4,$5,$6,$7,$8,$9)\nON CONFLICT(exchange,event_id,ts) DO NOTHING\n'

# tools/archivo/restaura_liq.py:41-46 (INSERTA_SQL; restaura_dia, armado con COLUMNAS y TIPOS)
LIQ_RESTAURA_SQL = 'WITH ins AS (INSERT INTO liquidations_realtime(ts,symbol,exchange,side,notional_usd,price,qty,event_id,avg_price) SELECT f.* FROM unnest($1::timestamptz[],$2::text[],$3::text[],$4::text[],$5::float8[],$6::float8[],$7::float8[],$8::text[],$9::float8[]) AS f(ts,symbol,exchange,side,notional_usd,price,qty,event_id,avg_price) WHERE NOT EXISTS (SELECT 1 FROM liquidations_realtime l WHERE l.exchange = f.exchange AND l.event_id = f.event_id) RETURNING 1) SELECT count(*) FROM ins'

# app/orderflow.py:105-105 (HORA_CERROJO; _escribe de orderflow_repone.py:564)
OF_HORA_CERROJO = "SELECT pg_advisory_xact_lock(hashtextextended('orderflow_celda_hora', 0))"

# app/orderflow.py:109-114 (DESMARCA_SQL; _escribe de orderflow_repone.py:565)
OF_DESMARCA_SQL = "\nWITH b AS (SELECT * FROM unnest($1::text[], $2::timestamptz[], $3::text[]) AS b(symbol, ts, venue)),\n     m AS (DELETE FROM orderflow_minuto_hecha d USING b\n            WHERE d.symbol = b.symbol AND d.ts = date_bin(interval '1 hour', b.ts, timestamptz '2000-01-01 00:00:00+00'))\nDELETE FROM orderflow_hora_hecha d USING b\n WHERE d.symbol = b.symbol AND d.venue = b.venue AND d.ts = date_bin(interval '1 hour', b.ts, timestamptz '2000-01-01 00:00:00+00')"

# scripts/orderflow_repone.py:95-95 (BORRA_SQL; _escribe, :566)
OF_BORRA_SQL = 'DELETE FROM orderflow_celda WHERE symbol = $1 AND ts = $2 AND venue = $3'

# scripts/orderflow_repone.py:96-99 (CELDAS_SQL; _escribe, :568)
OF_CELDAS_SQL = 'INSERT INTO orderflow_celda(ts,venue,symbol,nivel,compra_base,venta_base,compra_usd,venta_usd,\n                                            compras,ventas)\n   SELECT * FROM unnest($1::timestamptz[],$2::text[],$3::text[],$4::numeric[],$5::numeric[],\n                        $6::numeric[],$7::numeric[],$8::numeric[],$9::int[],$10::int[])'

# scripts/orderflow_repone.py:100-103 (COBERTURA_SQL; _escribe, :570)
OF_COBERTURA_SQL = '\nINSERT INTO orderflow_cobertura(ts,venue,symbol,segundos,operaciones,definitivo) VALUES ($1,$2,$3,60,$4,true)\nON CONFLICT (symbol,ts,venue) DO UPDATE SET segundos = 60, operaciones = EXCLUDED.operaciones, definitivo = true,\n                                            escrito = now()'

# app/orderflow.py:907-910 (GRANDES_SQL; _escribe de orderflow_repone.py:572)
OF_GRANDES_SQL = 'INSERT INTO orderflow_grande(ts,venue,symbol,precio,base,usd,compra,id,umbral_usd)\n   SELECT * FROM unnest($1::timestamptz[],$2::text[],$3::text[],$4::numeric[],\n                        $5::numeric[],$6::numeric[],$7::bool[],$8::text[],$9::numeric[])\n   ON CONFLICT DO NOTHING'
