-- Extraido literal de scripts/w1_corte_a_txt.py (linea 31). DuckDB 2.0. {...} = parametro que pone el guion.
WITH m AS (SELECT ts, open o, high h, low l, close c, delta*close dlt FROM ohlcv
           WHERE symbol='BTCUSDT_PERP.A' AND "interval"='5min' AND ts >= TIMESTAMPTZ '2026-07-18 00:00:00+00' AND ts < TIMESTAMPTZ '2026-12-16 00:00:00+00'),
s AS (SELECT to_timestamp((epoch(ts)::BIGINT // 300) * 300) ts, sum(buy_vol_usd-sell_vol_usd) sn FROM spot_trades_agg
      WHERE symbol='BTC' AND exchange='combined' AND "interval"='1min' GROUP BY 1),
l AS (SELECT ts, long_liq ll, short_liq sl FROM liquidations WHERE symbol='BTCUSDT_PERP.A' AND "interval"='5min'),
oi AS (SELECT ts, oi_close FROM open_interest WHERE symbol='BTCUSDT_PERP.A' AND "interval"='5min')
SELECT epoch(m.ts)::BIGINT, m.o, m.h, m.l, m.c, m.dlt, s.sn, l.ll, l.sl, oi.oi_close/m.c
FROM m LEFT JOIN s USING(ts) LEFT JOIN l USING(ts) LEFT JOIN oi USING(ts) ORDER BY m.ts
