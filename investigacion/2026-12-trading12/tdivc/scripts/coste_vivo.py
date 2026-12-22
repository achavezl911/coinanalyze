"""Lo que costaria en vivo: segundos de CPU de cada lectura con las velas justas, y filas que habria que leer (DISENO.md)."""
from __future__ import annotations

import time

import familias as F
import lib as L
import mide as M
import numpy as np
import pandas as pd
import perfil as P

VELAS = 400  # las que necesita la definicion mas larga (60 de separacion, 60 de vida de un nivel, 50 de D) con holgura


def mide(f, veces: int = 30) -> float:
    t = []
    for _ in range(veces):
        a = time.perf_counter()
        f()
        t.append(time.perf_counter() - a)
    return 1000 * float(np.median(t))


def main() -> None:
    filas = []
    fin = L.a_minuto("2025-06-30")
    for marco, m in L.MARCOS.items():
        ini = max(0, (fin // m - VELAS) * m)
        b = {k: x[ini:fin // m * m] for k, x in L.carga("BTC", series=["o", "h", "l", "c", "v", "dperp", "dspot", "oi"]).items()}
        v = L.velas(b, m)
        filas.append({"marco": marco, "velas": len(v["c"]), "minutos_leidos": len(b["c"]), "agrupar_ms": mide(lambda b=b, m=m: L.velas(b, m), 5),
                      "tendencia_ms": mide(lambda v=v: [f(v) for f in F.TENDENCIAS.values()]),
                      "divergencias_ms": mide(lambda v=v, k=marco: [F.avisos(f, x, v, k) for f, x in (("F2", "perp"), ("F2", "spot"), ("F4", "regular"))], 5),
                      "roturas_ms": mide(lambda v=v: F.roturas(v), 5)})
    b = {k: x[fin - 1440:fin] for k, x in L.carga("BTC", series=["h", "l", "c", "v"]).items()}
    t = pd.DataFrame(filas)
    M.escribe(t, "coste_vivo")
    print(t.round(2).to_string(index=False))
    print("niveles de un dia:", P.__doc__.splitlines()[0], len(b["c"]), "minutos")


if __name__ == "__main__":
    main()
