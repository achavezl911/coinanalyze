"""Contraste del principal: una cifra clave por modulo de subagente, recalculada con codigo propio y sin leer sus salidas.
uso: python contrastes.py <mercados|t41|t26> ..."""
import sys

import duckdb
import numpy as np

import lib_medidas as lm

V2 = "/datos/derivados/v2"
con = duckdb.connect()
con.execute("SET threads=4; SET memory_limit='10GB'; SET TimeZone='UTC'")

if "mercados" in sys.argv:
    # liderazgo BTC, seleccion: corr de retornos log de cierre de 1 min Binance perpetuo(t) con Bybit perpetuo(t-1), (t), (t+1)
    for bolsa in ("binance", "bybit"):
        con.execute(f"""CREATE TABLE r_{bolsa} AS SELECT t, ln(c / c_prev) r FROM (
            SELECT epoch(ts)::BIGINT t, cierre c, lag(cierre) OVER (ORDER BY ts) c_prev, lag(epoch(ts)::BIGINT) OVER (ORDER BY ts) t_prev
            FROM read_parquet('{V2}/velas_1m/bolsa={bolsa}/mercado=perpetuo/simbolo=BTC/mes=202[45]-*/datos.parquet')
            WHERE ts >= TIMESTAMPTZ '2023-12-31 23:00:00+00' AND ts < TIMESTAMPTZ '2025-07-01 00:10:00+00')
            WHERE c IS NOT NULL AND c_prev IS NOT NULL AND t - t_prev = 60""")
    print("mercados · liderazgo BTC seleccion (n, corr x_t con y_t-1, y_t, y_t+1):", con.execute("""
        SELECT count(*), round(corr(x.r, a.r), 5), round(corr(x.r, b.r), 5), round(corr(x.r, c.r), 5)
        FROM r_binance x JOIN r_bybit a ON a.t = x.t - 60 JOIN r_bybit b ON b.t = x.t JOIN r_bybit c ON c.t = x.t + 60
        WHERE x.t >= epoch(TIMESTAMPTZ '2024-01-01 00:00:00+00') AND x.t < epoch(TIMESTAMPTZ '2025-07-01 00:00:00+00')""").fetchall())
if "t41" in sys.argv:
    g = con.execute(f"""SELECT count(*), sum(usd), count(DISTINCT (ts_ms // 86400000)) FROM read_parquet('{V2}/grandes/bolsa=binance/mercado=perpetuo/simbolo=BTC/mes=2024-*/datos.parquet')
        WHERE tipo = 'ejecucion' AND usd >= 1000000""").fetchall()[0]
    h = con.execute(f"""SELECT sum(usd) FROM read_parquet('{V2}/histograma/bolsa=binance/mercado=perpetuo/simbolo=BTC/mes=2024-*/datos.parquet') WHERE tipo = 'ejecucion'""").fetchall()[0][0]
    v = con.execute(f"""SELECT sum(volumen_usd), count(*) FROM read_parquet('{V2}/velas_1h/bolsa=binance/mercado=perpetuo/simbolo=BTC/mes=2024-*/datos.parquet')""").fetchall()[0]
    print(f"t41 · Binance perpetuo BTC 2024, ejecuciones >= 1 M USD: {g[0]} ({g[0] / 366:.2f} por dia, en {g[2]} dias), {g[1] / 1e9:.2f} mil M USD = "
          f"{100 * g[1] / h:.3f} % del volumen del histograma ({h / 1e9:.1f} mil M) y {100 * g[1] / v[0]:.3f} % del de velas_1h ({v[0] / 1e9:.1f} mil M, {v[1]} horas)")
if "t26" in sys.argv:
    f = lm.lee_funding("/datos/externo/binance-vision/funding", "BTCUSDT")
    m = (f["t"] >= 1704067200) & (f["t"] < 1735689600)
    print(f"t26 · funding Binance BTC 2024: {int(m.sum())} pagos, suma {100 * f['tasa'][m].sum():.4f} % del nominal (lo paga el largo), media {1e4 * f['tasa'][m].mean():.4f} pb por pago, "
          f"positivos {100 * (f['tasa'][m] > 0).mean():.1f} %")
if "m2" in sys.argv:
    # BTC: toque de alguna barrera a 1 sigma, ventanas sin solape desde 00:00Z, velas de 1 min, por tercil de sigma (cortes del tramo), con sigma x raiz(h)
    # y con sigma directa al horizonte (HAR directo sobre ln de la RV media de h dias, con Jensen). Se informa seleccion y diferencia tercil bajo - alto.
    k = dict(np.load("/datos/investigacion/fable-1216/comun/k1m_BTCUSDT.npz"))
    b = lm.barras(k["t"], k["o"], k["h"], k["l"], k["c"], 300)
    dias, rv, _ = lm.rv_diaria(b["t"], b["c"])
    L = np.log(rv)
    p1 = lm.har_expansivo(L, dias)
    pos = {int(d): i for i, d in enumerate(dias)}
    for hd in (1, 3, 9):
        ph = lm.har_expansivo(L, dias, horizonte=hd) if hd > 1 else p1
        filas = []
        d0 = int(dias[0])
        for d in range(d0 + ((-d0) % hd), int(dias[-1]) - hd + 1, hd):
            i = pos.get(d)
            if i is None or not np.isfinite(p1["har"][i]) or not np.isfinite(ph["har"][i]):
                continue
            a = np.searchsorted(k["t"], d * lm.DIA)
            z = np.searchsorted(k["t"], (d + hd) * lm.DIA)
            if z - a != hd * 1440:
                continue
            e = k["o"][a]
            mx, mn = np.log(k["h"][a:z].max() / e), -np.log(k["l"][a:z].min() / e)
            s_raiz = np.sqrt(np.exp(p1["har"][i]) * hd)                                    # la del asistente (sin Jensen)
            s_dir = np.sqrt(np.exp(ph["har"][i] + ph["s2"][i] / 2) * hd)                    # directa al horizonte, con Jensen
            filas.append((d, s_raiz, s_dir, max(mx, mn) >= s_raiz, max(mx, mn) >= s_dir, np.log(rv[i:i + hd].sum())))
        F = np.array(filas, dtype=float)
        tr = lm.tramo_de_dia(F[:, 0])
        for cod, nombre in lm.TRAMOS.items():
            m = tr == cod
            out = [f"m2 · BTC {hd} d {nombre:9s} n={int(m.sum()):4d}"]
            for col_s, col_t, etiq in ((1, 3, "sigma x raiz(h)"), (2, 4, "directa+Jensen")):
                s, toca = F[m, col_s], F[m, col_t]
                c1, c2 = np.percentile(s, 100 / 3), np.percentile(s, 200 / 3)
                out.append(f"{etiq}: toca {100 * toca.mean():.1f} % · tercil bajo-alto {100 * (toca[s < c1].mean() - toca[s >= c2].mean()):+.1f} pts · "
                           f"media RV/prevista {np.mean(np.exp(F[m, 5]) / s ** 2):.3f}")
            print(" | ".join(out))
