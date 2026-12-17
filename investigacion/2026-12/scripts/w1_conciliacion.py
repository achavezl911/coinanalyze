"""W1: conciliacion de dias de #32, cotejos de datos de #32-R1/#33 sobre el corte y conciliacion corte de produccion /
corte publico (v2) / Binance Vision en las fechas comunes.
uso: python w1_conciliacion.py <dir del corte> <q15.txt> <dir comun>"""
import sys

import duckdb
import numpy as np

corte, q15, comun = sys.argv[1:4]
con = duckdb.connect()
con.execute("SET threads=4; SET TimeZone='UTC'")
for t in ("ohlcv", "spot_trades_agg", "orderflow_minuto"):
    con.execute(f"CREATE VIEW {t} AS SELECT * FROM read_csv_auto('{corte}/{t}.csv.gz')")

# --- 1. dias de #32: que dias tienen alguna observacion valida (z con > 200 previas y retorno siguiente) por variable
R = [l.rstrip("\n").split("|") for l in open(q15)]
T0 = 1787011200
R = [r for r in R if int(r[0]) >= T0]
t = np.array([int(r[0]) for r in R])
f = lambda x: float(x) if x != "" else np.nan  # noqa: E731
c = np.array([f(r[4]) for r in R])
sn = np.array([f(r[6]) for r in R])
oi = np.array([f(r[12]) for r in R])
N = len(t)
y1 = np.full(N, np.nan)
y1[:-1] = np.where(t[1:] - t[:-1] == 900, 1.0, np.nan)
doi = np.full(N, np.nan)
doi[1:] = np.where((t[1:] - t[:-1] == 900) & np.isfinite(oi[1:]) & np.isfinite(oi[:-1]), 1.0, np.nan)
dias_cal = np.arange(T0 // 86400, t[-1] // 86400 + 1)
print(f"#32 sobre el corte: cubos de 15 min desde 08-18: {N}; primer cubo {np.datetime64(int(t[0]), 's')}, ultimo {np.datetime64(int(t[-1]), 's')}; "
      f"dias naturales {len(dias_cal)}; cubos esperados sin huecos {(t[-1] - t[0]) // 900 + 1}; saltos entre cubos consecutivos != 15 min: {int((np.diff(t) != 900).sum())}")
for nombre, x in (("flujo_spot", sn), ("ret_15m", np.ones(N)), ("doi", doi)):
    previas = np.concatenate([[0], np.cumsum(np.isfinite(x))[:-1]])
    vale = (previas > 200) & np.isfinite(x) & np.isfinite(y1)
    dias = np.unique(t[vale] // 86400)
    faltan = [str(np.datetime64(int(d), "D")) for d in dias_cal if d not in set(dias)]
    por_dia = np.bincount((t[vale] // 86400 - dias_cal[0]).astype(int), minlength=len(dias_cal))
    print(f"  {nombre:10s}: dias con dato {len(dias)}; sin dato: {faltan}; dias con < 48 cubos validos: "
          f"{[str(np.datetime64(int(dias_cal[i]), 'D')) + ':' + str(int(por_dia[i])) for i in range(len(dias_cal)) if 0 < por_dia[i] < 48]}; "
          f"cubos con el dato ausente: {int((~np.isfinite(x)).sum())}")

# --- 2. cotejos de #32-R1 (d2.sql, al.sql) y de #33 (ohlcv frente a Binance Vision, noviembre)
print("d2.sql (delta de ohlcv 1 min frente a orderflow_minuto binance_usdm, mismo ts, 11-10 18:00..fin del corte):")
print(con.execute("""
SELECT s, count(*), count(m.ts), sum(CASE WHEN abs(o.delta-(m.compra_base-m.venta_base))<0.01 THEN 1 ELSE 0 END) iguales,
       round(100.0*sum(CASE WHEN abs(o.delta-(m.compra_base-m.venta_base))<0.01 THEN 1 ELSE 0 END)/count(m.ts),1) pct,
       round(corr(o.delta, m.compra_base-m.venta_base),4), round(sum(abs(o.volume-(m.compra_base+m.venta_base)))/nullif(sum(o.volume),0)*100,3)
FROM (SELECT *, CASE symbol WHEN 'BTCUSDT_PERP.A' THEN 'BTC' WHEN 'ETHUSDT_PERP.A' THEN 'ETH' ELSE 'SOL' END s FROM ohlcv
      WHERE symbol IN ('BTCUSDT_PERP.A','ETHUSDT_PERP.A','SOLUSDT_PERP.A') AND "interval"='1min' AND ts >= TIMESTAMPTZ '2026-11-10 18:00:00+00') o
LEFT JOIN orderflow_minuto m ON m.venue='binance_usdm' AND m.symbol=o.s AND m.ts=o.ts GROUP BY s ORDER BY s""").fetchall())
print("al.sql (corr del flujo spot del minuto ts con la vela ts+k, 12-01..12-08): ", con.execute("""
SELECT k, round(corr(s.buy_vol_usd-s.sell_vol_usd, o.close-o.open),3) FROM spot_trades_agg s JOIN (SELECT unnest([-1,0,1]) k) ON true
JOIN ohlcv o ON o.symbol='BTCUSDT_PERP.A' AND o."interval"='1min' AND o.ts = s.ts + k*INTERVAL 1 MINUTE
WHERE s.symbol='BTC' AND s.exchange='combined' AND s."interval"='1min' AND s.ts >= TIMESTAMPTZ '2026-12-01 00:00:00+00' AND s.ts < TIMESTAMPTZ '2026-12-08 00:00:00+00'
GROUP BY k ORDER BY k""").fetchall())
k = dict(np.load(f"{comun}/k1m_BTCUSDT.npz"))
con.execute("CREATE TABLE bv AS SELECT * FROM (SELECT unnest($1) t, unnest($2) c, unnest($3) v, unnest($4) tb)", [k["t"].tolist()[3500000:], k["c"].tolist()[3500000:], k["v"].tolist()[3500000:], k["tb"].tolist()[3500000:]])
con.execute("""CREATE TABLE prod AS SELECT epoch(ts)::BIGINT t, close c, volume v, buy_volume tb FROM ohlcv WHERE symbol='BTCUSDT_PERP.A' AND "interval"='1min'""")
for nombre, a, b in (("noviembre 2026 (#33)", "2026-11-01", "2026-12-01"), ("corte entero 08-18..12-15", "2026-08-18", "2026-12-15")):
    r = con.execute(f"""SELECT (SELECT count(*) FROM bv WHERE t >= epoch(TIMESTAMPTZ '{a} 00:00:00+00') AND t < epoch(TIMESTAMPTZ '{b} 00:00:00+00')),
        count(*), round(100.0*avg(CASE WHEN abs(p.c-bv.c) < 1e-9 THEN 1 ELSE 0 END),3), round(100.0*sum(p.v)/sum(bv.v),2), round(100.0*sum(p.tb)/sum(bv.tb),2),
        round(100.0*avg(CASE WHEN abs(p.v-bv.v) <= 1e-6*bv.v THEN 1 ELSE 0 END),2)
        FROM prod p JOIN bv USING(t) WHERE t >= epoch(TIMESTAMPTZ '{a} 00:00:00+00') AND t < epoch(TIMESTAMPTZ '{b} 00:00:00+00')""").fetchall()[0]
    print(f"ohlcv 1 min de produccion frente a Binance Vision, {nombre}: minutos BV {r[0]}, comunes {r[1]}, cierre igual {r[2]} %, "
          f"volumen prod/BV {r[3]} %, compra prod/BV {r[4]} %, minutos con volumen identico {r[5]} %")
# --- 3. corte publico (v2, operaciones reales hasta 11-12) frente a produccion y a Binance Vision en las fechas comunes
con.execute("""CREATE TABLE pub AS SELECT epoch(ts)::BIGINT t, cierre c, volumen_base v, compra_base tb, cobertura FROM
  read_parquet('/datos/derivados/v2/velas_1m/bolsa=binance/mercado=perpetuo/simbolo=BTC/mes=2026-*/datos.parquet') WHERE ts >= TIMESTAMPTZ '2026-08-18 00:00:00+00'""")
for nombre, otra in (("produccion (ohlcv)", "prod"), ("Binance Vision (velas)", "bv")):
    r = con.execute(f"""SELECT (SELECT count(*) FROM pub), (SELECT max(t) FROM pub), count(*), round(100.0*avg(CASE WHEN abs(p.c-o.c) < 1e-9 THEN 1 ELSE 0 END),3),
        round(100.0*sum(o.v)/sum(p.v),3), round(100.0*sum(o.tb)/sum(p.tb),3) FROM pub p JOIN {otra} o USING(t) WHERE p.c IS NOT NULL""").fetchall()[0]
    print(f"corte publico v2 (08-18..11-12) frente a {nombre}: minutos v2 {r[0]} (ultimo {np.datetime64(int(r[1]), 's')}), comunes {r[2]}, cierre igual {r[3]} %, "
          f"volumen otra/v2 {r[4]} %, compra otra/v2 {r[5]} %")
