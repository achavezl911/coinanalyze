"""Lo que se apoya en el OI, con su primera version al lado (la que leia los OI a 0 como dato). Se corre tras a_ballena.py y t39.py.

OI_PRIMERA.tsv es la copia fija de lo publicado en dca9edd4. Aqui se compara con las tablas recien hechas, se anota la primera
version en las filas de A_CONTRASTES.tsv y T39_RANGOS.tsv que cambiaron, y sale OI_CORREGIDO.tsv, que es lo que lee hipotesis.py.
`corrige_oi.py --puntos` solo cuenta los puntos con el OI al alza.
"""

from __future__ import annotations

import sys

import numpy as np
from a_ballena import TR, oi_ventana
from hipotesis import lee
from lib import ACTIVOS, carga, escribe_tsv
from sucesos import Serie, eventos

CIFRAS = ("n", "n_ef", "efecto", "lo", "hi", "p", "p_holm", "neto_pb", "neto_lo", "neto_hi")
DE_OI = {"A_CONTRASTES.tsv": ("A5",), "T39_RANGOS.tsv": ("B4", "B7", "B8")}
MARCA = "PRIMERA VERSION, con los OI a 0 leidos como dato: "


def puntos_al_alza() -> list[dict]:
    """% de los puntos de futuros en los que el OI en contratos sube en su ventana. Descriptivo: sin control ni contraste."""
    out = []
    SS = {a: (Serie(a, "perpetuo"), np.asarray(carga(a, "oi_base"), float)) for a in ACTIVOS}
    for t in TR:
        for lado, nom in ((1, "compra pasiva"), (-1, "venta pasiva")):
            x = np.array([oi_ventana(oi, e["j"]) for S, oi in SS.values() for e in eventos(S, t) if e["lado"] == lado])
            x = x[np.isfinite(x)]
            out.append({"tabla": "OI_CORREGIDO.tsv", "contraste": f"% de puntos con el OI al alza ({nom})", "tramo": t, "n": str(len(x)), "efecto": f"{100 * np.mean(x > 0):.6g}"})
    return out


def en_palabras(x: dict) -> str:
    """Una fila de cifras en una linea, para la nota."""
    def r(k: str, d: int = 3) -> str:
        return f"{float(x[k]):+.{d}f}"
    s = f"efecto {r('efecto')} [{r('lo')}, {r('hi')}], n {x['n']}, Holm {float(x['p_holm']):.2g}"
    return s + (f", neto {r('neto_pb', 1)} pb" if x.get("neto_pb") else "")


def main() -> None:
    nuevas = puntos_al_alza()
    if "--puntos" in sys.argv:
        for x in nuevas:
            print(x)
        return
    tablas = {f: lee(f) for f in DE_OI}
    for f, xs in tablas.items():
        for x in xs:
            x["nota"] = x["nota"].split("; " + MARCA)[0]  # correrlo dos veces no la repite
            if x["contraste"] in DE_OI[f]:
                nuevas.append({"tabla": f, **x})
    primera = {(x["tabla"], x["contraste"], x["tramo"]): x for x in lee("OI_PRIMERA.tsv")}
    assert len(primera) == len(nuevas) == len({(x["tabla"], x["contraste"], x["tramo"]) for x in nuevas})
    out = []
    for x in sorted(nuevas, key=lambda x: list(primera).index((x["tabla"], x["contraste"], x["tramo"]))):
        v = primera[x["tabla"], x["contraste"], x["tramo"]]
        cambia = any(x.get(k, "") != v[k] for k in (*CIFRAS, "nota") if not (k == "nota" and x["tabla"] == "OI_CORREGIDO.tsv"))
        dicho = MARCA + en_palabras(v) if cambia and v["lo"] else ""
        out.append({"tabla": x["tabla"], "contraste": x["contraste"], "tramo": x["tramo"], "cambia": "si" if cambia else "no",
                    **{f"{k}_{w}": y.get(k, "") for k in CIFRAS for w, y in (("primera", v), ("corregida", x))}, "primera_version": dicho})
        if dicho:
            x["nota"] += "; " + dicho
        print(x["contraste"], x["tramo"], "CAMBIA" if cambia else "igual", {k: (v[k], x.get(k, "")) for k in CIFRAS if x.get(k, "") != v[k]})
    escribe_tsv("OI_CORREGIDO.tsv", out)
    for f in DE_OI:
        filas = tablas[f]
        notas = {(x["contraste"], x["tramo"]): x["nota"] for x in nuevas if x["tabla"] == f}
        escribe_tsv(f, [x | {"nota": notas.get((x["contraste"], x["tramo"]), x["nota"])} for x in filas])


if __name__ == "__main__":
    main()
