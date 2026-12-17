-- Extraido literal de scripts/w1_conciliacion.py (linea 44). DuckDB 2.0. {...} = parametro que pone el guion.
SELECT s, count(*), count(m.ts), sum(CASE WHEN abs(o.delta-(m.compra_base-m.venta_base))<0.01 THEN 1 ELSE 0 END) iguales,
       round(100.0*sum(CASE WHEN abs(o.delta-(m.compra_base-m.venta_base))<0.01 THEN 1 ELSE 0 END)/count(m.ts),1) pct,
       round(corr(o.delta, m.compra_base-m.venta_base),4), round(sum(abs(o.volume-(m.compra_base+m.venta_base)))/nullif(sum(o.volume),0)*100,3)
FROM (SELECT *, CASE symbol WHEN 'BTCUSDT_PERP.A' THEN 'BTC' WHEN 'ETHUSDT_PERP.A' THEN 'ETH' ELSE 'SOL' END s FROM ohlcv
      WHERE symbol IN ('BTCUSDT_PERP.A','ETHUSDT_PERP.A','SOLUSDT_PERP.A') AND "interval"='1min' AND ts >= TIMESTAMPTZ '2026-11-10 18:00:00+00') o
LEFT JOIN orderflow_minuto m ON m.venue='binance_usdm' AND m.symbol=o.s AND m.ts=o.ts GROUP BY s ORDER BY s
