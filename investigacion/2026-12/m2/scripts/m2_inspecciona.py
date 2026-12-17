"""M2 · inspeccion de insumos (no mide nada: solo formas, fechas y cabeceras)."""
import os
import sys

import numpy as np

COMUN = "/datos/investigacion/fable-1216/comun"
print(sorted(os.listdir(COMUN)))
for s in ("BTCUSDT", "ETHUSDT", "SOLUSDT"):
    z = np.load(f"{COMUN}/k1m_{s}.npz")
    t = z["t"]
    d = np.diff(t)
    print(s, z.files, len(t), t[0], t[-1], "huecos", int((d != 60).sum()), "min ausentes", int((d[d != 60] // 60 - 1).sum()),
          [(int(t[i]), int(d[i])) for i in np.flatnonzero(d != 60)[:4]], z["o"].dtype)
    with open(f"{COMUN}/har_{s}.tsv") as f:
        filas = f.read().splitlines()
    print("  har", len(filas), "|", filas[0], "|", filas[1], "|", filas[400], "|", filas[-1])
if len(sys.argv) > 1:
    for raiz in ("/datos/historia", "/datos/derivados/v2"):
        print(raiz, sorted(os.listdir(raiz))[:40])
