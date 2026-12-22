"""Barras de 1 segundo de Binance (mismo reloj para los tres activos) en 12 meses fijados en el preregistro C.

Salida: <DATOS>/s1_<mercado>_<activo>_<AAAA-MM>.npz con p (ultimo precio del segundo, NaN si no hubo), v (USD) y d (USD neto
agresor). El indice k es el segundo [mes + k, mes + k + 1); su cierre se conoce en k + 1.
"""
import sys
import zipfile
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pyarrow as pa
import pyarrow.compute as pcm
import pyarrow.csv as pc
from lib import DATOS

HIST = "/datos/historia"
MESES = {"ajuste": ("2021-03", "2021-09", "2022-03", "2022-09", "2023-03", "2023-09"),
         "seleccion": ("2024-03", "2024-09", "2025-03"), "usado": ("2025-09", "2026-03", "2026-09")}
SERIES = (("futuros", "BTC"), ("futuros", "ETH"), ("futuros", "SOL"), ("spot", "BTC"))
COLS = ["a", "precio", "cantidad", "f", "l", "t", "vende"]


def una(tarea):
    mercado, s, mm = tarea
    pa.set_cpu_count(1)
    ini = np.datetime64(mm + "-01", "s")
    n = int((np.datetime64(mm, "M") + np.timedelta64(1, "M")).astype("datetime64[s]").astype(np.int64) - ini.astype(np.int64))
    ini = int(ini.astype(np.int64))
    p, v, d = np.full(n, np.nan, np.float32), np.zeros(n), np.zeros(n)
    cols = COLS + (["mejor"] if mercado == "spot" else [])
    tipos = {"precio": pa.float64(), "cantidad": pa.float64(), "t": pa.int64(), "vende": pa.string(), "a": pa.string()}
    with zipfile.ZipFile(f"{HIST}/binance-{mercado}/{s}USDT/{s}USDT-aggTrades-{mm}.zip") as z:
        nombre = z.namelist()[0]
        with z.open(nombre) as f:
            cab = 0 if f.read(1).isdigit() else 1
        with z.open(nombre) as f:
            lector = pc.open_csv(f, read_options=pc.ReadOptions(column_names=cols, skip_rows=cab, block_size=32 << 20,
                                                                use_threads=False),
                                 convert_options=pc.ConvertOptions(column_types=tipos, include_columns=["precio", "cantidad", "t", "vende"]))
            for lote in lector:
                t = lote["t"].to_numpy()
                t = np.where(t > 10**14, t // 1000, t)
                k = t // 1000 - ini
                bien = (k >= 0) & (k < n)
                precio = lote["precio"].to_numpy()
                usd = precio * lote["cantidad"].to_numpy()
                vende = pcm.equal(pcm.utf8_lower(lote["vende"]), "true").to_numpy(zero_copy_only=False)
                if not bien.all():
                    k, precio, usd, vende = k[bien], precio[bien], usd[bien], vende[bien]
                if not k.size:
                    continue
                v += np.bincount(k, usd, n)
                d += np.bincount(k, np.where(vende, -usd, usd), n)
                ult = np.flatnonzero(np.diff(k, append=n + 1) != 0)  # los aggTrades vienen en orden de tiempo
                p[k[ult]] = precio[ult]
    np.savez(f"{DATOS}/s1_{mercado}_{s}_{mm}.npz", p=p, v=v.astype(np.float32), d=d.astype(np.float32))
    return mercado, s, mm, int(np.isfinite(p).sum()), n


def main():
    tareas = [(m, s, mm) for tramo in MESES.values() for mm in tramo for m, s in SERIES]
    if len(sys.argv) > 1:
        tareas = [t for t in tareas if t[2] in sys.argv[1:]]
    with ProcessPoolExecutor(4) as ex:
        for r in ex.map(una, tareas):
            print(*r, flush=True)


if __name__ == "__main__":
    main()
