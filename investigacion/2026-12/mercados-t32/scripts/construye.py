"""Extrae de velas_1m (operaciones reales) una rejilla completa de minutos por serie: cierre, volumen USD,
n de operaciones y cobertura. No mide nada. Salida privada: PRIV/m1_<bolsa>_<mercado>_<simbolo>.npz"""
import os
import sys

import duckdb
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib_mt32 import PRIV, SIMBOLOS, T0, T_CORTE

os.makedirs(PRIV, exist_ok=True)
con = duckdb.connect()
con.execute("SET threads=4; SET memory_limit='10GB'")
N = (T_CORTE - T0) // 60
for bolsa in ("binance", "bybit", "okx"):
    for mercado in ("perpetuo", "spot"):
        for sim in SIMBOLOS:
            glob = f"/datos/derivados/v2/velas_1m/bolsa={bolsa}/mercado={mercado}/simbolo={sim}/*/datos.parquet"
            tab = con.sql(
                f"SELECT epoch(ts)::BIGINT AS t, cierre, volumen_usd, n_operaciones, cobertura "
                f"FROM read_parquet('{glob}') WHERE epoch(ts) >= {T0} AND epoch(ts) < {T_CORTE} ORDER BY 1"
            ).to_arrow_table()
            t = tab["t"].to_numpy()
            i = (t - T0) // 60
            assert (t % 60 == 0).all() and len(np.unique(i)) == len(i)
            c = np.full(N, np.nan)
            v = np.full(N, np.nan, dtype=np.float32)
            n = np.full(N, -1, dtype=np.int32)
            cob = np.zeros(N, dtype=np.int8)
            c[i] = tab["cierre"].to_numpy(zero_copy_only=False).astype(float)
            v[i] = tab["volumen_usd"].to_numpy(zero_copy_only=False).astype(np.float32)
            nn = tab["n_operaciones"].to_numpy(zero_copy_only=False).astype(float)
            n[i] = np.where(np.isnan(nn), -1, nn).astype(np.int32)
            cb = tab["cobertura"].to_numpy(zero_copy_only=False).astype(float)
            cob[i] = np.where(np.isnan(cb), 0, cb).astype(np.int8)
            c[cob == 0] = np.nan
            np.savez(f"{PRIV}/m1_{bolsa}_{mercado}_{sim}.npz", c=c, v=v, n=n, cob=cob)
            pri = int(t[0]) if len(t) else 0
            print(bolsa, mercado, sim, "filas", len(t), "desde", np.datetime64(pri, "s"),
                  "cob%", round(100 * cob.mean(), 2), "con_precio%", round(100 * np.isfinite(c).mean(), 2), flush=True)
