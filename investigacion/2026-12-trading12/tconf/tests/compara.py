"""Tras limpio.sh: las 32 celdas del envoltorio y las de confirma.py solo, los dos por el base.py de verdad, cifra a cifra. A tablas/PRUEBAS.tsv."""
from __future__ import annotations

import larga as G
import pandas as pd
import pasos as P

ESC = "limpio, con base.py"
filas: list[dict] = []
c = P.PRUEBAS / "crudo-limpio"
G.iguales(filas, ESC, "envoltorio = confirma.py solo", P.envuelto(c, P.L1), P.solo(c, P.L1))
G.cuadran(filas, ESC, c, P.L1)
d = pd.DataFrame(filas)
if G.SALIDA.exists():
    v = pd.read_csv(G.SALIDA, sep="\t")
    d = pd.concat([d, v[v["escenario"] != ESC]], ignore_index=True)
G.SALIDA.parent.mkdir(exist_ok=True)
d.to_csv(G.SALIDA, sep="\t", index=False, float_format="%.8g")
print(P.envuelto(c, P.L1)[["id", "n", "efecto", "veredicto"]].to_string())
