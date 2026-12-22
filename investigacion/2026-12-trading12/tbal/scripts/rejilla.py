"""Pasa las velas de 1 minuto de v2 a columnas .npy sobre la rejilla de minutos (una vez; ~1,3 GB).

Con cobertura 0 el volumen es NaN (hueco); con cobertura 1 y sin operaciones es 0 y el precio NaN.
"""

from __future__ import annotations

import glob

import duckdb
import numpy as np

from lib import ACTIVOS, BOLSAS, DATOS, N_MIN, T0, V2

COLS = {("binance", "perpetuo"): ("apertura", "maximo", "minimo", "cierre", "compra_usd", "venta_usd", "oi_base",
                                  "funding_tasa"),
        ("binance", "spot"): ("maximo", "minimo", "cierre", "compra_usd", "venta_usd")}
RESTO = ("compra_usd", "venta_usd")
DOBLE = {"apertura", "maximo", "minimo", "cierre", "oi_base", "funding_tasa"}

(DATOS / "min").mkdir(parents=True, exist_ok=True)
(DATOS / "tmp").mkdir(parents=True, exist_ok=True)
con = duckdb.connect()
con.execute(f"SET memory_limit='5GB'; SET threads=4; SET temp_directory='{DATOS}/tmp'; SET TimeZone='UTC'")
base = int(T0.timestamp())
for activo in ACTIVOS:
    for bolsa in BOLSAS:
        for mercado in ("perpetuo", "spot"):
            fs = sorted(glob.glob(f"{V2}/velas_1m/bolsa={bolsa}/mercado={mercado}/simbolo={activo}/mes=*/datos.parquet"))
            cols = COLS.get((bolsa, mercado), RESTO)
            r = con.execute(f"SELECT (epoch(ts)::BIGINT - {base}) // 60 AS i, {', '.join(cols)} "
                            f"FROM read_parquet({fs!r}, hive_partitioning=0)").fetchnumpy()
            i = np.asarray(r["i"], np.int64)
            assert len(np.unique(i)) == len(i)
            ok = (i >= 0) & (i < N_MIN)
            for c in cols:
                v = np.ma.filled(np.ma.asarray(r[c], float), np.nan)
                a = np.full(N_MIN, np.nan, np.float64 if c in DOBLE else np.float32)
                a[i[ok]] = v[ok]
                np.save(DATOS / "min" / f"{activo}_{bolsa}_{mercado}_{c}.npy", a)
            print(activo, bolsa, mercado, len(i), int(np.isfinite(a).sum()), flush=True)
