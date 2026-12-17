-- Extraido literal de scripts/w1_corte_a_txt.py (linea 16). DuckDB 2.0. {...} = parametro que pone el guion.
WITH m AS (SELECT (epoch(ts)::BIGINT // 900) * 900 t, arg_min(open, ts) o, max(high) h, min(low) l, arg_max(close, ts) c, count(*) n
           FROM ohlcv WHERE symbol='BTCUSDT_PERP.A' AND "interval"='5min' GROUP BY 1),
s AS (SELECT (epoch(ts)::BIGINT // 900) * 900 t, sum(buy_vol_usd-sell_vol_usd)/1e6 sn, sum(buy_vol_usd+sell_vol_usd)/1e6 sv
      FROM spot_trades_agg WHERE symbol='BTC' AND exchange='combined' AND "interval"='1min' GROUP BY 1),
f AS (SELECT (epoch(ts)::BIGINT // 900) * 900 t, sum(buy_vol_usd-sell_vol_usd)/1e6 fn, sum(buy_vol_usd+sell_vol_usd)/1e6 fv
      FROM futures_trades_agg WHERE symbol='BTCUSDT_PERP.A' AND exchange='combined' AND "interval"='1min' GROUP BY 1),
l AS (SELECT (epoch(ts)::BIGINT // 900) * 900 t, sum(long_liq)/1e6 ll, sum(short_liq)/1e6 sl
      FROM liquidations WHERE symbol='BTCUSDT_PERP.A' AND "interval"='5min' GROUP BY 1),
o AS (SELECT (epoch(o.ts)::BIGINT // 900) * 900 t, arg_max(o.oi_close/p.close, o.ts) oi
      FROM open_interest o JOIN ohlcv p ON p.symbol=o.symbol AND p."interval"='5min' AND p.ts=o.ts
      WHERE o.symbol='BTCUSDT_PERP.A' AND o."interval"='5min' GROUP BY 1)
SELECT m.t, m.o, m.h, m.l, m.c, m.n, s.sn, s.sv, f.fn, f.fv, l.ll, l.sl, o.oi
FROM m LEFT JOIN s USING(t) LEFT JOIN f USING(t) LEFT JOIN l USING(t) LEFT JOIN o USING(t) ORDER BY m.t
