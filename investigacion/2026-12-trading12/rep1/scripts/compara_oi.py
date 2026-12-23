"""El unico cambio de regla, medido aparte: el OI leido en la fila que cierra (ahora) contra la de cinco minutos despues (como lo leia el estudio).

Las dos lecturas sobre la MISMA cinta reparada; la tercera columna es lo publicado. Escribe tablas/OI_ETIQUETA.tsv.
"""
from __future__ import annotations

import pandas as pd
import rep  # antes que los modulos del estudio

# isort: split
import comun as C
import numpy as np
from vara import holm

CIFRAS = ["n", "n_ef", "valor", "control", "efecto", "li", "ls", "p", "nota"]
CLAVE = ["familia", "hipotesis", "celda", "tramo"]


def lee(carpeta) -> pd.DataFrame:
    d = pd.concat([pd.read_csv(carpeta / f"{t}.tsv", sep="\t") for t in ("T50Q", "T55Q")])
    return d[(d["familia"].eq("T50-Q") & d["hipotesis"].str.startswith("Q3")) | (d["familia"].eq("T55-Q") & d["hipotesis"].str.startswith("Q1"))][CLAVE + CIFRAS]


def signos_que_cambian() -> pd.DataFrame:
    """En cuantas horas (y tramos de 4 h de BTC) dice otra cosa el signo del OI segun la fila que se lea."""
    filas = []
    for s in C.ACTIVOS:
        oi = C.carga(s, ["oi"])["oi"]
        for h, nom in ((60, "1 h (T50-Q3)"), (240, "4 h (T55-Q1)")):
            if h == 240 and s != "BTC":
                continue
            e = np.arange(C.a_minuto("2020-09-01"), len(oi) - 300, h)
            a, b = np.log(oi[e + h + 4] / oi[e + 4]), np.log(oi[e + h - 1] / oi[e - 1])
            for t, (d, f) in C.TRAMOS.items():
                q = (e >= C.a_minuto(d)) & (e + h <= min(C.a_minuto(f), C.a_minuto(rep.CIEGO))) & np.isfinite(a) & np.isfinite(b)
                filas.append({"moneda": s, "ventana": nom, "tramo": t, "n": int(q.sum()), "otro_signo_%": 100 * float(((a < 0) != (b < 0))[q].mean())})
    return pd.DataFrame(filas)


def main() -> None:
    base = rep.DATOS / f"tablas{rep.VUELTA}"
    d = lee(rep.ESTUDIO / "tablas").merge(lee(base / "foto"), on=CLAVE, suffixes=("_publicado", "_foto")).merge(
        lee(base / "nuevo").rename(columns={k: f"{k}_cierra" for k in CIFRAS}), on=CLAVE)
    d.to_csv(rep.REP / "tablas/OI_ETIQUETA.tsv", sep="\t", index=False, float_format="%.6g")
    print(d[["hipotesis", "celda", "tramo", "n_publicado", "n_foto", "n_cierra", "efecto_publicado", "efecto_foto", "efecto_cierra", "li_cierra", "ls_cierra", "p_foto", "p_cierra"]].to_string(max_colwidth=40))
    x = signos_que_cambian()
    x.to_csv(rep.REP / "tablas/OI_SIGNO.tsv", sep="\t", index=False, float_format="%.4g")
    print(x.to_string())
    t = pd.read_csv(base / "nuevo/T50Q.tsv", sep="\t")
    for tramo, g in t[t["estado"] == "preregistrado"].groupby("tramo"):
        print(tramo, "Holm de Q3 en su familia de 6:", holm(g["p"].to_numpy())[g["hipotesis"].str.startswith("Q3").to_numpy()])


if __name__ == "__main__":
    main()
