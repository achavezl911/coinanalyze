"""EXPLORATORIO, pedido por lo que salio en fases_despues.tsv: ¿el climax frena la caida (o la subida), o el precio sigue?

Tras cada climax conocido (fase A de fases.py, 1h y 4h) se mira r12 en la direccion de la TEORIA (largo tras climax de venta, corto tras climax de compra) contra la
tasa base de la misma moneda, trimestre, hora y tipo de dia, y contra velas igual de grandes y con el mismo volumen que NO cumplen el climax (sin extremo de 40 velas).
Escribe tablas/climax.tsv.
"""
from __future__ import annotations

from multiprocessing import get_context

import contrastes as C
import fases as F
import lib as L
import numpy as np
import pandas as pd
from base import ACTIVOS, carga


def trabajo(x: tuple[str, str]) -> pd.DataFrame:
    return casos(*x, L.a_minuto(L.TRAMOS["seleccion"][1]))


def casos(s: str, marco: str, fin: int | None = None) -> pd.DataFrame:
    """Climax y velas fuertes sin climax con su desenlace, hasta el minuto `fin`."""
    m = L.MARCOS[marco]
    b = carga(s, fin)
    v = L.velas(b, m)
    f, u = F.rasgos_fijos(v), L.universo(b, v, m)
    trozos = []
    sube = np.r_[np.nan, np.diff(np.log(v["c"]))]
    for lado, w in ((1, v), (-1, F.espejo(v))):
        sc = F.climax(w, f)
        fuerte = f["fuerte"] & ~sc & (lado * sube < 0)
        for tipo, a in (("climax", F.maquina(w, f)["A"].to_numpy()), ("vela fuerte sin climax", np.flatnonzero(fuerte))):
            e = (a + 1) * m
            d = pd.DataFrame({"tipo": tipo, "a": a, "e": e, "lado": lado, "m": m, "terc": v["terc"][a], "s": v["s"][a], "tramo": L.tramo_de(e, L.PLAZO * m), "bloque": L.bloque_de(e, m), "mes": L.bloque_de(e, 1)})
            contra = L.con_lado(u, a, np.full(len(a), -lado))  # la operacion contraria a la teoria: seguir el movimiento
            trozos.append(pd.concat([d, L.con_lado(u, a, np.full(len(a), lado)), contra[["pb", "neto"]].add_prefix("sigue_")], axis=1))
    t = pd.concat(trozos)
    return t[(t["terc"] > 0) & (t["tramo"] != "")].assign(moneda=s, marco=marco, definicion="D1")


def main() -> None:
    with get_context("fork").Pool(5) as p:
        t = pd.concat(p.map(trabajo, [(s, k) for k in ("1h", "4h") for s in ACTIVOS], chunksize=1), ignore_index=True)
    filas = []
    for marco in ("1h", "4h"):
        base = C.lee("base", (marco,))
        for tr in ("ajuste", "seleccion"):
            for lado, nom in ((1, "climax de venta"), (-1, "climax de compra"), (0, "los dos")):
                q = t[(t["marco"] == marco) & (t["tramo"] == tr) & ((t["lado"] == lado) | (lado == 0))]
                a, c = q[q["tipo"] == "climax"], q[q["tipo"] != "climax"]
                x, z = C.contra_base(a, base[base["tramo"] == tr], "r12"), C.contra_azar(a, c, "r12")
                n = L.media(a["sigue_neto"], a["bloque"], np.unique(a["bloque"]))
                filas.append({"marco": marco, "tramo": tr, "que": nom, "n": len(a), "n_ef": z["n_ef"], "r12": a["r12"].mean(), "menos_base": x["x"], "li": x["li"], "ls": x["ls"], "p": x["p"],
                              "menos_vela_fuerte": z["x"], "vf_li": z["li"], "vf_ls": z["ls"], "vf_p": z["p"], "seguir_neto_pb": n["x"], "sn_li": n["li"], "sn_ls": n["ls"]})
    o = pd.DataFrame(filas)
    C.escribe(o, "climax")
    print(o.round(3).to_string(index=False))


if __name__ == "__main__":
    main()
