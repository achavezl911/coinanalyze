"""Contraste del principal para T26: phi AR(1) a 5 min del desvio del basis de BTC (Binance, perpetuo/spot) en seleccion.
Codigo propio, a partir de la definicion escrita del modulo (no usa sus ficheros intermedios)."""
import duckdb
import numpy as np

V2 = "/datos/derivados/v2"
con = duckdb.connect()
con.execute("SET threads=4; SET memory_limit='8GB'; SET TimeZone='UTC'")
T0, T1 = 1701388800, 1751328000          # 2023-12-01 .. 2025-07-01 (el mes previo da la media movil de 7 dias)
INI = 1704067200                          # 2024-01-01


def cierres(mercado):
    f = con.execute(f"""SELECT epoch(ts)::BIGINT t, cierre FROM read_parquet('{V2}/velas_1m/bolsa=binance/mercado={mercado}/simbolo=BTC/mes=202[345]-*/datos.parquet')
        WHERE cierre IS NOT NULL AND epoch(ts) >= {T0} AND epoch(ts) < {T1} AND (epoch(ts)::BIGINT // 60) % 5 = 4""").fetchnumpy()
    return f["t"], f["cierre"]


n = (T1 - T0) // 300
b = np.full(n, np.nan)
tp, cp = cierres("perpetuo")
ts, cs = cierres("spot")
vp, vs = np.full(n, np.nan), np.full(n, np.nan)
vp[(tp - T0) // 300] = cp
vs[(ts - T0) // 300] = cs
b = (vp / vs - 1) * 1e4
ok = np.isfinite(b)
s = np.concatenate(([0.0], np.cumsum(np.where(ok, b, 0.0))))
c = np.concatenate(([0], np.cumsum(ok)))
i = np.arange(n)
lo = np.maximum(i - 2016, 0)
cnt = c[i] - c[lo]
med = np.where(cnt >= 1008, (s[i] - s[lo]) / np.maximum(cnt, 1), np.nan)
med[i < 2016] = np.nan
d = b - med
k = np.arange(1, n)
t_k = T0 + k * 300 + 240
m = np.isfinite(d[k]) & np.isfinite(d[k - 1]) & (t_k >= INI) & (t_k < T1)
x, y = d[k - 1][m], d[k][m]
phi = np.cov(x, y, bias=True)[0, 1] / x.var()
print(f"t26 · phi BTC seleccion: n={len(x)} phi={phi:.6f} semivida={5 * np.log(0.5) / np.log(phi):.1f} min · Sx={x.sum():.3f} Sy={y.sum():.3f} Sxx={(x * x).sum():.3f} Sxy={(x * y).sum():.3f}"
      f" · barras validas {int(ok.sum())} de {n}")
