"""Los 21 textos SQL que escribian ohlcv, open_interest, oi_bybit, funding_rate, predicted_funding_rate,
liquidations, long_short_ratio, spot_trades_agg y metrics_snapshot en 7da53970, copiados de
`git show 7da53970:<fichero>` (fichero:lineas en el comentario). Los cuatro de upsert_ohlc_metric ya formateados
con su (table, prefix); el rollup con cada valor de _CONFLICTO_5M.
"""

# app/ingest.py:157-164 (upsert_ohlcv)
OHLCV_UPSERT_SQL = '\n        INSERT INTO ohlcv(ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx)\n        VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11)\n        ON CONFLICT(symbol,interval,ts) DO UPDATE SET\n          open=EXCLUDED.open, high=EXCLUDED.high, low=EXCLUDED.low, close=EXCLUDED.close,\n          volume=EXCLUDED.volume, buy_volume=EXCLUDED.buy_volume,\n          tx=EXCLUDED.tx, btx=EXCLUDED.btx\n        '

# app/ingest.py:203-236 (rollup_ohlcv_5m, only_missing=False)
OHLCV_ROLLUP_ACTUALIZA_SQL = "\n        WITH bars AS (\n          SELECT\n            date_bin('5 minutes'::interval, ts, TIMESTAMPTZ '1970-01-01') AS bucket,\n            symbol,\n            (array_agg(open ORDER BY ts))[1] AS open,\n            max(high) AS high,\n            min(low) AS low,\n            (array_agg(close ORDER BY ts DESC))[1] AS close,\n            sum(volume) AS volume,\n            sum(buy_volume) AS buy_volume,\n            sum(tx)::bigint AS tx,\n            sum(btx)::bigint AS btx\n          FROM ohlcv\n          WHERE interval = '1min'\n            AND symbol = ANY($1::text[])\n            AND ts >= to_timestamp($2)\n            AND ts <= to_timestamp($3)\n          GROUP BY bucket, symbol\n          -- Una vela de 5 min exige sus 5 minutos. Sin esto se persistian velas de 2 o 3\n          -- minutos (incluida la del bucket en curso) indistinguibles de una vela cerrada:\n          -- menos volumen, menos rango y un delta que alimentaba ATR, estructura y perfiles.\n          HAVING COUNT(*) = 5\n        ), upserted AS (\n          INSERT INTO ohlcv(\n            ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx\n          )\n          SELECT bucket,symbol,'5min',open,high,low,close,volume,buy_volume,tx,btx\n          FROM bars\n          ON CONFLICT(symbol,interval,ts) DO UPDATE SET\n            open=EXCLUDED.open, high=EXCLUDED.high, low=EXCLUDED.low,\n            close=EXCLUDED.close, volume=EXCLUDED.volume,\n            buy_volume=EXCLUDED.buy_volume, tx=EXCLUDED.tx, btx=EXCLUDED.btx\n          RETURNING 1\n        )\n        SELECT count(*) FROM upserted\n        "

# app/ingest.py:203-236 (rollup_ohlcv_5m, only_missing=True)
OHLCV_ROLLUP_SOLO_FALTAN_SQL = "\n        WITH bars AS (\n          SELECT\n            date_bin('5 minutes'::interval, ts, TIMESTAMPTZ '1970-01-01') AS bucket,\n            symbol,\n            (array_agg(open ORDER BY ts))[1] AS open,\n            max(high) AS high,\n            min(low) AS low,\n            (array_agg(close ORDER BY ts DESC))[1] AS close,\n            sum(volume) AS volume,\n            sum(buy_volume) AS buy_volume,\n            sum(tx)::bigint AS tx,\n            sum(btx)::bigint AS btx\n          FROM ohlcv\n          WHERE interval = '1min'\n            AND symbol = ANY($1::text[])\n            AND ts >= to_timestamp($2)\n            AND ts <= to_timestamp($3)\n          GROUP BY bucket, symbol\n          -- Una vela de 5 min exige sus 5 minutos. Sin esto se persistian velas de 2 o 3\n          -- minutos (incluida la del bucket en curso) indistinguibles de una vela cerrada:\n          -- menos volumen, menos rango y un delta que alimentaba ATR, estructura y perfiles.\n          HAVING COUNT(*) = 5\n        ), upserted AS (\n          INSERT INTO ohlcv(\n            ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx\n          )\n          SELECT bucket,symbol,'5min',open,high,low,close,volume,buy_volume,tx,btx\n          FROM bars\n          ON CONFLICT(symbol,interval,ts) DO NOTHING\n          RETURNING 1\n        )\n        SELECT count(*) FROM upserted\n        "

# app/daily_agg.py:657-660 (apply_retention)
OHLCV_RETENCION_SQL = "DELETE FROM ohlcv WHERE (interval='1min' AND ts < now() - make_interval(days => $1)) OR (interval='5min' AND ts < now() - make_interval(days => $2)) OR (interval='4hour' AND ts < now() - make_interval(days => $2))"

# app/ingest.py:283-291 (upsert_ohlc_metric, table='open_interest' prefix='oi')
OPEN_INTEREST_UPSERT_SQL = '\n        INSERT INTO open_interest(ts,symbol,interval,oi_open,oi_high,oi_low,oi_close)\n        VALUES($1,$2,$3,$4,$5,$6,$7)\n        ON CONFLICT(symbol,interval,ts) DO UPDATE SET\n          oi_open=EXCLUDED.oi_open,\n          oi_high=EXCLUDED.oi_high,\n          oi_low=EXCLUDED.oi_low,\n          oi_close=EXCLUDED.oi_close\n        '

# app/daily_agg.py:665-665 (apply_retention)
OPEN_INTEREST_RETENCION_SQL = 'DELETE FROM open_interest WHERE ts < now() - make_interval(days => $1)'

# app/ingest.py:283-291 (upsert_ohlc_metric, table='oi_bybit' prefix='oi')
OI_BYBIT_UPSERT_SQL = '\n        INSERT INTO oi_bybit(ts,symbol,interval,oi_open,oi_high,oi_low,oi_close)\n        VALUES($1,$2,$3,$4,$5,$6,$7)\n        ON CONFLICT(symbol,interval,ts) DO UPDATE SET\n          oi_open=EXCLUDED.oi_open,\n          oi_high=EXCLUDED.oi_high,\n          oi_low=EXCLUDED.oi_low,\n          oi_close=EXCLUDED.oi_close\n        '

# app/daily_agg.py:668-668 (apply_retention)
OI_BYBIT_RETENCION_SQL = 'DELETE FROM oi_bybit WHERE ts < now() - make_interval(days => $1)'

# app/ingest.py:283-291 (upsert_ohlc_metric, table='funding_rate' prefix='fr')
FUNDING_RATE_UPSERT_SQL = '\n        INSERT INTO funding_rate(ts,symbol,interval,fr_open,fr_high,fr_low,fr_close)\n        VALUES($1,$2,$3,$4,$5,$6,$7)\n        ON CONFLICT(symbol,interval,ts) DO UPDATE SET\n          fr_open=EXCLUDED.fr_open,\n          fr_high=EXCLUDED.fr_high,\n          fr_low=EXCLUDED.fr_low,\n          fr_close=EXCLUDED.fr_close\n        '

# app/daily_agg.py:671-671 (apply_retention)
FUNDING_RATE_RETENCION_SQL = 'DELETE FROM funding_rate WHERE ts < now() - make_interval(days => $1)'

# app/ingest.py:283-291 (upsert_ohlc_metric, table='predicted_funding_rate' prefix='pfr')
PREDICTED_FUNDING_RATE_UPSERT_SQL = '\n        INSERT INTO predicted_funding_rate(ts,symbol,interval,pfr_open,pfr_high,pfr_low,pfr_close)\n        VALUES($1,$2,$3,$4,$5,$6,$7)\n        ON CONFLICT(symbol,interval,ts) DO UPDATE SET\n          pfr_open=EXCLUDED.pfr_open,\n          pfr_high=EXCLUDED.pfr_high,\n          pfr_low=EXCLUDED.pfr_low,\n          pfr_close=EXCLUDED.pfr_close\n        '

# app/daily_agg.py:674-674 (apply_retention)
PREDICTED_FUNDING_RATE_RETENCION_SQL = 'DELETE FROM predicted_funding_rate WHERE ts < now() - make_interval(days => $1)'

# app/ingest.py:319-324 (upsert_liquidations)
LIQUIDATIONS_UPSERT_SQL = '\n        INSERT INTO liquidations(ts,symbol,interval,long_liq,short_liq)\n        VALUES($1,$2,$3,$4,$5)\n        ON CONFLICT(symbol,interval,ts) DO UPDATE SET\n          long_liq=EXCLUDED.long_liq, short_liq=EXCLUDED.short_liq\n        '

# app/daily_agg.py:677-677 (apply_retention)
LIQUIDATIONS_RETENCION_SQL = 'DELETE FROM liquidations WHERE ts < now() - make_interval(days => $1)'

# app/ingest.py:360-365 (upsert_long_short)
LONG_SHORT_RATIO_UPSERT_SQL = '\n        INSERT INTO long_short_ratio(ts,symbol,interval,long_pct,short_pct,ratio)\n        VALUES($1,$2,$3,$4,$5,$6)\n        ON CONFLICT(symbol,interval,ts) DO UPDATE SET\n          long_pct=EXCLUDED.long_pct, short_pct=EXCLUDED.short_pct, ratio=EXCLUDED.ratio\n        '

# app/daily_agg.py:680-680 (apply_retention)
LONG_SHORT_RATIO_RETENCION_SQL = 'DELETE FROM long_short_ratio WHERE ts < now() - make_interval(days => $1)'

# app/ws_collector.py:277-294 (_write_minute)
SPOT_TRADES_AGG_MINUTO_SQL = '\n                        INSERT INTO spot_trades_agg(\n                          ts,symbol,exchange,venue_count,interval,buy_vol_usd,sell_vol_usd,\n                          inst_buy_usd,inst_sell_usd,mid_buy_usd,mid_sell_usd,\n                          retail_buy_usd,retail_sell_usd,trade_count,covered_seconds\n                        ) VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15)\n                        ON CONFLICT(symbol,exchange,interval,ts) DO UPDATE SET\n                          buy_vol_usd=EXCLUDED.buy_vol_usd,\n                          sell_vol_usd=EXCLUDED.sell_vol_usd,\n                          inst_buy_usd=EXCLUDED.inst_buy_usd,\n                          inst_sell_usd=EXCLUDED.inst_sell_usd,\n                          mid_buy_usd=EXCLUDED.mid_buy_usd,\n                          mid_sell_usd=EXCLUDED.mid_sell_usd,\n                          retail_buy_usd=EXCLUDED.retail_buy_usd,\n                          retail_sell_usd=EXCLUDED.retail_sell_usd,\n                          trade_count=EXCLUDED.trade_count,\n                          covered_seconds=EXCLUDED.covered_seconds\n                        '

# app/ws_collector.py:298-325 (_write_minute)
SPOT_TRADES_AGG_COMBINADA_SQL = "\n                        INSERT INTO spot_trades_agg(\n                          ts,symbol,exchange,venue_count,interval,buy_vol_usd,sell_vol_usd,\n                          inst_buy_usd,inst_sell_usd,mid_buy_usd,mid_sell_usd,\n                          retail_buy_usd,retail_sell_usd,trade_count,covered_seconds\n                        )\n                        SELECT ts,symbol,'combined',2,'1min',\n                          SUM(buy_vol_usd),SUM(sell_vol_usd),SUM(inst_buy_usd),SUM(inst_sell_usd),\n                          SUM(mid_buy_usd),SUM(mid_sell_usd),SUM(retail_buy_usd),SUM(retail_sell_usd),\n                          SUM(trade_count)::integer,\n                          MIN(covered_seconds)\n                        FROM spot_trades_agg\n                        WHERE symbol=$1 AND ts=$2 AND exchange IN ('binance','bybit')\n                        GROUP BY ts,symbol\n                        HAVING COUNT(DISTINCT exchange)=2\n                        ON CONFLICT(symbol,exchange,interval,ts) DO UPDATE SET\n                          venue_count=EXCLUDED.venue_count,\n                          buy_vol_usd=EXCLUDED.buy_vol_usd,\n                          sell_vol_usd=EXCLUDED.sell_vol_usd,\n                          inst_buy_usd=EXCLUDED.inst_buy_usd,\n                          inst_sell_usd=EXCLUDED.inst_sell_usd,\n                          mid_buy_usd=EXCLUDED.mid_buy_usd,\n                          mid_sell_usd=EXCLUDED.mid_sell_usd,\n                          retail_buy_usd=EXCLUDED.retail_buy_usd,\n                          retail_sell_usd=EXCLUDED.retail_sell_usd,\n                          trade_count=EXCLUDED.trade_count,\n                          covered_seconds=EXCLUDED.covered_seconds\n                        "

# app/daily_agg.py:683-683 (apply_retention)
SPOT_TRADES_AGG_RETENCION_SQL = 'DELETE FROM spot_trades_agg WHERE ts < now() - make_interval(days => $1)'

# app/metrics.py:750-764 (insert_snapshot)
METRICS_SNAPSHOT_INSERTA_SQL = '\n        INSERT INTO metrics_snapshot(\n          ts, symbol, price, oi, oi_chg_24h_pct, oi_vol_24h_ratio, vol_24h,\n          delta_3min, cvd_session, cvd_nyse_session, cvd_spot_24h,\n          cvd_spot_session, oi_bybit, liq_ratio_24h, cvd_diff_24h,\n          cvd_diff_ses, fr_avg, pfr_avg, long_liq_24h, short_liq_24h,\n          whale_intensity, whale_label, regime_score, regime_label, price_dir_1h,\n          btr_15m, btr_1h, btr_24h, pfr_fr_div, price_cutoff_at,\n          metrics_cutoff_at, spot_vol_24h, cvd_spot_imbalance_24h,\n          cvd_fut_imbalance_24h, regime_logic_version\n        ) VALUES (\n          clock_timestamp(), $1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17,\n          $18,$19,$20,$21,$22,$23,$24,$25,$26,$27,$28,$29,$30,$31,$32,$33,$34\n        )\n        '

# app/daily_agg.py:686-686 (apply_retention)
METRICS_SNAPSHOT_RETENCION_SQL = 'DELETE FROM metrics_snapshot WHERE ts < now() - make_interval(days => $1)'
