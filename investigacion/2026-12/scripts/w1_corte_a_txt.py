"""W1 nivel A: rehace sobre el corte de produccion (DuckDB) las consultas q15.sql y q5.sql del asistente y escribe
q15.txt y q5.txt con el formato de psql sin alinear (campos con |, nulo = vacio) que leen mide2.py y r1.py.
La logica es la del SQL original; solo cambia el motor y que `now() - 150 days` se sustituye por «todo el corte»
(no cambia nada: mide2.py descarta lo anterior a 2026-08-18 y la serie de 5 min empieza el 07-23).
uso: python w1_corte_a_txt.py <dir del corte> <dir de salida>"""
import sys

import duckdb

corte, salida = sys.argv[1], sys.argv[2]
con = duckdb.connect()
con.execute("SET threads=4; SET TimeZone='UTC'")
for t in ("ohlcv", "spot_trades_agg", "futures_trades_agg", "liquidations", "open_interest"):
    con.execute(f"CREATE VIEW {t} AS SELECT * FROM read_csv_auto('{corte}/{t}.csv.gz')")

Q15 = """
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
"""
Q5 = """
WITH m AS (SELECT ts, open o, high h, low l, close c, delta*close dlt FROM ohlcv
           WHERE symbol='BTCUSDT_PERP.A' AND "interval"='5min' AND ts >= TIMESTAMPTZ '2026-07-18 00:00:00+00' AND ts < TIMESTAMPTZ '2026-12-16 00:00:00+00'),
s AS (SELECT to_timestamp((epoch(ts)::BIGINT // 300) * 300) ts, sum(buy_vol_usd-sell_vol_usd) sn FROM spot_trades_agg
      WHERE symbol='BTC' AND exchange='combined' AND "interval"='1min' GROUP BY 1),
l AS (SELECT ts, long_liq ll, short_liq sl FROM liquidations WHERE symbol='BTCUSDT_PERP.A' AND "interval"='5min'),
oi AS (SELECT ts, oi_close FROM open_interest WHERE symbol='BTCUSDT_PERP.A' AND "interval"='5min')
SELECT epoch(m.ts)::BIGINT, m.o, m.h, m.l, m.c, m.dlt, s.sn, l.ll, l.sl, oi.oi_close/m.c
FROM m LEFT JOIN s USING(ts) LEFT JOIN l USING(ts) LEFT JOIN oi USING(ts) ORDER BY m.ts
"""
for nombre, q in (("q15", Q15), ("q5", Q5)):
    filas = con.execute(q).fetchall()
    with open(f"{salida}/{nombre}.txt", "w") as f:
        for r in filas:
            f.write("|".join("" if v is None else repr(v) for v in r) + "\n")
    print(nombre, "filas", len(filas), "primera", filas[0][0], "ultima", filas[-1][0])
