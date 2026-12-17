"""Inventario de particiones y esquema (sin medir nada): columnas, meses por serie, tamanos en disco."""
import glob
import os

import duckdb

R = "/datos/derivados/v2"
con = duckdb.connect()
con.execute("SET threads=4; SET memory_limit='10GB'")
for t in ("grandes", "histograma", "velas_1h"):
    fs = sorted(glob.glob(f"{R}/{t}/*/*/*/*/datos.parquet"))
    print("==", t, "ficheros", len(fs), "GB", round(sum(os.path.getsize(f) for f in fs) / 1e9, 2))
    print(con.execute(f"DESCRIBE SELECT * FROM read_parquet('{fs[0]}')").fetchall())
    ser = {}
    for f in fs:
        p = f.split("/")
        k = (p[-5][6:], p[-4][8:], p[-3][8:])
        m = p[-2][4:]
        a = ser.setdefault(k, [m, m, 0, 0])
        a[0] = min(a[0], m); a[1] = max(a[1], m); a[2] += 1; a[3] += os.path.getsize(f)
    for k, a in sorted(ser.items()):
        print(" ", *k, a[0], a[1], a[2], "meses", round(a[3] / 1e6), "MB")
