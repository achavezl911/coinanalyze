"""Segunda cuenta del carry de T57 a 7 dias, pago a pago y sin base.py, comun.py ni t57.py.

Tiene que dar lo publicado en T57_carry.tsv: seleccion +28,45 pb (n 479) y los demas pagos -19,61 (n 4.384). En el ajuste salen unos
casos mas (2.247 y no 2.237) porque aqui no se tira el precio de hace mas de 5 minutos.
"""
from __future__ import annotations

import duckdb
import pandas as pd

V2 = "/datos/derivados/v2/velas_1m"
SEMANA = pd.Timedelta(days=7)
CORTE, FIN = pd.Timestamp("2024-01-01", tz="UTC"), pd.Timestamp("2025-07-01", tz="UTC")


def main() -> None:
    con = duckdb.connect()
    con.execute("SET memory_limit='4GB'; SET threads=4; SET TimeZone='UTC'")
    filas = []
    for s in ("BTC", "ETH", "SOL"):
        ruta = {m: f"read_parquet('{V2}/bolsa=binance/mercado={m}/simbolo={s}/*/*.parquet')" for m in ("perpetuo", "spot")}
        f = con.execute(
            f"select time_bucket(interval 1 minute, funding_ts + interval 30 second) as t, max(funding_tasa) as r from {ruta['perpetuo']}"
            " where cobertura = 1 and funding_tasa is not null group by 1 order by 1"
        ).df().set_index("t")["r"]
        precio = {}
        for m, r in ruta.items():
            d = con.execute(f"select ts, cierre from {r} where cobertura = 1 and cierre is not null and ts < '2025-07-10' order by ts").df()
            precio[m] = pd.Series(d["cierre"].to_numpy(dtype=float), pd.DatetimeIndex(d["ts"]))
        horas = f.index.to_series().diff().dt.total_seconds() / 3600
        f8 = f * 8 / horas.where(horas <= 8.5, 8.0)  # tras un hueco, y el primero, como si fueran de 8 h
        for k in range(8, len(f)):
            t = f.index[k]
            z = t + SEMANA
            if z > FIN or t < CORTE < z:
                continue
            sube = {m: p.asof(z) / p.asof(t) for m, p in precio.items()}
            cobra = f[(f.index > t) & (f.index <= z)].sum()
            filas.append(("ajuste" if t < CORTE else "seleccion", f8.iloc[k - 8: k + 1].mean() >= 0.0002, 1e4 * (cobra + sube["spot"] - sube["perpetuo"]) - 33))
    d = pd.DataFrame(filas, columns=["tramo", "regla", "neto_pb"]).dropna()
    print(d.groupby(["tramo", "regla"])["neto_pb"].agg(["size", "mean"]).round(2).to_string())


if __name__ == "__main__":
    main()
