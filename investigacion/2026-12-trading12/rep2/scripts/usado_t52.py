"""El tramo ya usado de T52, la MISMA mirada de `confirma.py usado` (2026-12-22) con otra cinta: contradicciones y avisos por semana.

    usado_t52.py CARPETA_DE_SCRIPTS_DE_TDISC

Solo lo congelado que sale de T52. Las otras siete medidas de aquella mirada (T53 y T57) no se repiten; Holm se rehace con sus p publicadas.
"""
from __future__ import annotations

import sys

sys.path.insert(0, sys.argv[1])
import comun as C  # noqa: I001 (depende de la carpeta desde la que se corra ruff)
import numpy as np
import pandas as pd
import t52

import confirma

d, _ = confirma.mide("usado", ["Q3_contradicciones"])
C.escribe(d, "REP2_usado_T52", 8)
f = confirma.frecuencias("usado")
C.escribe(f, "REP2_usado_frecuencia", 3)
# avisos y semanas en que la clase podia avisar: una semana sin dato no es una semana sin avisos
a, z = (C.a_minuto(x) for x in C.TRAMOS["usado"])
av = pd.read_parquet(t52.AVISOS)
av = av[(av["e"] >= a) & (av["e"] < z)]
t = av.groupby(["clase", "s"]).size().rename("avisos").reset_index()
t["por_semana"] = t["avisos"] / ((z - a) / 10080)
C.escribe(t, "REP2_usado_avisos", 6)
b = av[(av["clase"] == "ballena") & (av["s"] == "SOL")]
print("SOL ballena por mes:", dict(zip(*np.unique(C.a_fecha(b["e"]).strftime("%Y-%m"), return_counts=True), strict=True)))
print(d.to_string())
