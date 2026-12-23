"""El tramo ya usado (2025-07..2026-12-21), UNA vez y solo para lo congelado (C1..C5). No decide: otros estudios ya lo miraron.

Antes hay que correr `construye.py --usado`. Escribe tablas/usado.tsv y, si ya existe, se niega. Con --comprueba rehace las mismas cinco cuentas y las compara con lo
publicado, sin escribir: sirve para el que revisa, no da otra lectura.
"""
from __future__ import annotations

import sys

import climax as X
import confirma as F
import contrastes as C
import pandas as pd
from base import ACTIVOS


def main() -> None:
    ya, mira = C.AQUI / "tablas" / "usado.tsv", sys.argv[1:] == ["--comprueba"]
    if ya.exists() and not mira:
        sys.exit("el tramo ya usado se abre UNA vez y ya se abrio")
    cl = pd.concat([X.casos(s, "1h") for s in ACTIVOS])
    lee = [C.lee(k, carpeta="tablas_usado") for k in ("alertas", "alertas_c")]
    t = F.cinco(*lee, cl[cl["tramo"] == "usado"], C.lee("base", ("1h",), "tablas_usado")).drop(columns="veredicto").assign(tramo="tramo ya usado")
    if mira:
        v = pd.read_csv(ya, sep="\t")
        pd.testing.assert_frame_equal(v, t.reset_index(drop=True)[list(v.columns)], check_dtype=False, rtol=1e-4)
        print("igual que lo publicado")
        return
    C.escribe(t, "usado")
    print(t.to_string())


if __name__ == "__main__":
    main()
