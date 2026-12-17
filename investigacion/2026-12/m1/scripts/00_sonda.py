"""Sonda de estructura (no mide nada): esquema de v2, cabecera de har_*.tsv y forma de los npz."""
import glob
import re

import duckdb
import numpy as np

for ln in open("/datos/derivados/v2/ESQUEMA.md", encoding="utf-8"):
    if re.search(r"velas_1m|cobertura|n_operaciones|unidad|minuto sin|instante|\bts\b", ln, re.I):
        print("ESQ|", ln.rstrip()[:400])
C = "/datos/investigacion/fable-1216/comun/"
for s in ("BTCUSDT", "ETHUSDT", "SOLUSDT"):
    z = np.load(C + f"k1m_{s}.npz")
    t = z["t"]
    print(s, z.files, len(t), t[0], t[-1], "huecos>60s:", int((np.diff(t) != 60).sum()))
    with open(C + f"har_{s}.tsv") as f:
        ls = f.readlines()
    print(" har:", len(ls), "|", ls[0].strip(), "|", ls[1].strip()[:60], "|", ls[400].strip()[:200], "|", ls[-1].strip()[:200])
con = duckdb.connect()
con.execute("SET threads=4; SET memory_limit='10GB'")
B = "/datos/derivados/v2/velas_1m/"
for b in sorted(glob.glob(B + "bolsa=*/mercado=*/simbolo=*")):
    ms = sorted(glob.glob(b + "/mes=*"))
    print(b.replace(B, ""), len(ms), ms[0][-7:] if ms else "", ms[-1][-7:] if ms else "")
p = B + "bolsa=binance/mercado=perpetuo/simbolo=BTC/mes=2026-10/datos.parquet"
print(con.execute(f"DESCRIBE SELECT * FROM read_parquet('{p}')").fetchall())
for r in con.execute(f"SELECT * FROM read_parquet('{p}') LIMIT 3").fetchall():
    print(r)
print(con.execute(f"SELECT count(*), count(cierre) FROM read_parquet('{p}')").fetchall() if True else "")
