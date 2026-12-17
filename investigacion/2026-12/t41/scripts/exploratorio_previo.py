"""EXPLORATORIO (no preregistrado): contraste con cifras del estudio previo de T41 (20261211-2046-t41-ballenas.md, A2).
1) Binance perpetuo BTC, 2022-10..2023-03, por mes: eventos/dia y % de volumen de >= 1 M contando S y M.
2) En esa ventana, valores que toma el umbral semanal d (M) y dg (M).
3) Ultimo umbral dg vigente (semana del 2026-11-09) por mercado y simbolo."""
import numpy as np
import pandas as pd

P = "/datos/investigacion/fable-1216/t41/p2"
E = pd.Timestamp("1970-01-01")
n = "binance_perpetuo_BTC"
ev = pd.read_parquet(f"{P}/{n}_eventos.parquet")
ev["mes"] = (E + pd.to_timedelta(ev["h"] // 24, unit="D")).dt.strftime("%Y-%m")
ev = ev[(ev["mes"] >= "2022-10") & (ev["mes"] <= "2023-03")]
g = ev.groupby(["mes", "tipo"]).agg(n_a=("n_a", "sum"), u_a=("u_a", "sum"), u_tot=("u_tot", "sum"), dias=("h", lambda x: x.nunique() / 24))
g["ev_dia"] = g["n_a"] / g["dias"]
g["pct_vol"] = 100 * g["u_a"] / g["u_tot"]
print(g[["dias", "ev_dia", "pct_vol"]].round(2).unstack(1).to_string())
d = pd.read_parquet(f"{P}/{n}_dias.parquet")
d["f"] = E + pd.to_timedelta(d["d"], unit="D")
v = d[(d["f"] >= "2022-10-01") & (d["f"] < "2023-04-01") & (d["d"] % 7 == 4)]
for c in ("k_dM", "k_dgM"):
    k = v[c].to_numpy()
    print(c, "semanas", len(k), "cambios", int((np.diff(k) != 0).sum()), "valores USD", sorted({int(round(2 ** (x / 2))) for x in k}))
for m in ("perpetuo", "spot"):
    for s in ("BTC", "ETH", "SOL"):
        d = pd.read_parquet(f"{P}/binance_{m}_{s}_dias.parquet")
        u = d[d["d"] == (pd.Timestamp("2026-11-09") - E).days]
        print(m, s, "dg M 2026-11-09:", int(round(2 ** (u["k_dgM"].iloc[0] / 2))), "| d M binance:", int(round(2 ** (u["k_dM"].iloc[0] / 2))))
