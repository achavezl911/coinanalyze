"""El gq.py congelado con el punto (c) en medio: sus casos, la marca de ventana sin precio y sus cuentas. Sin huecos da lo mismo que gq.py.

Lo lanza envoltorio.py como `mide_gq.py futuro`, con el entorno del estudio y su carpeta de guiones en TCONF_GUIONES.
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.environ["TCONF_GUIONES"])

import gq  # noqa: E402
import huecos as H  # noqa: E402
from comun import SALIDA, TRAMOS, a_minuto, anota  # noqa: E402


def main() -> None:
    desde = a_minuto(TRAMOS["futuro"][0])
    todos = gq.prepara()
    d, n = H.marca(todos, SALIDA / "base", desde)
    gq.FILAS.clear()
    gq.q1(d)
    gq.q3q4(d)
    for f in gq.FILAS:
        f["familia"] = "T58-Q"
    anota(gq.FILAS, f"T58Q{gq.SUF}.tsv")
    d, m = H.marca(todos, SALIDA / "base", desde, H.VISITA)  # r.py lee este fichero y mira ademas 7 dias atras
    d.to_parquet(SALIDA / "gq_casos.parquet")
    print("zonas fuera por falta de precio:", n, "en T58-Q4 y", m, "en R2")


if __name__ == "__main__":
    main()
