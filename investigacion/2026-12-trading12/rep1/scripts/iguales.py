"""Que series de la base cambian de la cinta de antes a la reparada, y donde. De aqui sale que se repite y que no.

Escribe tablas/SERIES_CAMBIADAS.tsv: por moneda, serie y tramo, minutos con dato antes y ahora, y minutos cuyo valor es otro.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import rep  # antes que los modulos del estudio

# isort: split
import comun as C


def main() -> None:
    filas = []
    for s in C.ACTIVOS:
        for f in sorted((rep.DATOS / "antes/base").glob(f"{s}_*.npy")):
            a, b = (np.load(rep.DATOS / k / "base" / f.name, mmap_mode="r") for k in ("antes", "nuevo"))
            for t, (d, h) in {**C.TRAMOS, "ajuste desde 2023": ("2023-01-01", "2024-01-01")}.items():
                q = slice(C.a_minuto(d), min(C.a_minuto(h), C.a_minuto(rep.CIEGO)))
                x, y = np.asarray(a[q]), np.asarray(b[q])
                vx, vy = np.isfinite(x), np.isfinite(y)
                filas.append({"moneda": s, "serie": f.stem[4:], "tramo": t, "con_dato_antes": int(vx.sum()), "con_dato_ahora": int(vy.sum()),
                              "se_pierden": int((vx & ~vy).sum()), "se_ganan": int((vy & ~vx).sum()), "otro_valor": int((vx & vy & (x != y)).sum())})
    d = pd.DataFrame(filas)
    d["cambia"] = (d[["se_pierden", "se_ganan", "otro_valor"]].sum(axis=1) > 0).astype(int)
    d.to_csv(rep.REP / "tablas/SERIES_CAMBIADAS.tsv", sep="\t", index=False)
    print(d[d["cambia"] == 1].drop(columns="cambia").to_string())
    igual = d.groupby("serie")["cambia"].sum()
    print("series sin un solo minuto distinto:", ", ".join(igual[igual == 0].index))


if __name__ == "__main__":
    main()
