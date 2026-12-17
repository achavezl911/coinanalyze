-- Extraido literal de scripts/w1_conciliacion.py (linea 51). DuckDB 2.0. {...} = parametro que pone el guion.
SELECT k, round(corr(s.buy_vol_usd-s.sell_vol_usd, o.close-o.open),3) FROM spot_trades_agg s JOIN (SELECT unnest([-1,0,1]) k) ON true
JOIN ohlcv o ON o.symbol='BTCUSDT_PERP.A' AND o."interval"='1min' AND o.ts = s.ts + k*INTERVAL 1 MINUTE
WHERE s.symbol='BTC' AND s.exchange='combined' AND s."interval"='1min' AND s.ts >= TIMESTAMPTZ '2026-12-01 00:00:00+00' AND s.ts < TIMESTAMPTZ '2026-12-08 00:00:00+00'
GROUP BY k ORDER BY k
