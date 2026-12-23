"""La maquinaria es la misma: con la cinta de antes, los programas del estudio devuelven lo que el estudio publico, celda a celda.

Escribe tablas/REPRODUCE.tsv (diez cifras a la vista) y falla si UNA cifra de cualquier tabla repetida no sale igual (error relativo > 2e-5, el redondeo del TSV).
"""
from __future__ import annotations

import sys

import numpy as np
import pandas as pd
import rep

CLAVE = ["familia", "hipotesis", "celda", "tramo"]
CIFRAS = ["n", "n_ef", "valor", "control", "efecto", "li", "ls", "p", "neto", "neto_li", "neto_ls"]
TABLAS = ["E1", "E3", "E4", "E5", "T50Q", "R", "T55Q"]
SUELTAS = {"E5_estados": ["moneda", "tramo"], "E5_normal": ["moneda", "tramo"], "T50Q3_sesiones": ["tramo", "moneda", "grupo"]}
DIEZ = [("E1", "BTC 5m precio=medio", "ajuste"), ("E1", "ETH 1h precio=medio", "ajuste"), ("E1", "SOL 4h precio=medio", "seleccion"), ("E3", "ETH 1h", "ajuste"), ("E4", "BTC 5m", "ajuste"),
        ("E5", "ETH", "seleccion"), ("T50-Q", "tres monedas", "ajuste"), ("T50-Q", "tres monedas", "seleccion"), ("R4", "SOL 5m", "ajuste"), ("T55-Q", "BTC", "ajuste")]


def lee(carpeta, t: str) -> pd.DataFrame:
    return pd.read_csv(carpeta / f"{t}.tsv", sep="\t")


def distintas(a: pd.DataFrame, b: pd.DataFrame, clave: list[str], cifras: list[str]) -> pd.DataFrame:
    """Filas de a y b (misma clave) con alguna cifra distinta; una fila que falte en un lado tambien es distinta."""
    m = a.merge(b, on=clave, how="outer", suffixes=("_pub", "_rep"), indicator=True)
    x, y = (m[[c + k for c in cifras]].to_numpy(float) for k in ("_pub", "_rep"))
    igual = np.isclose(x, y, rtol=2e-5, atol=1e-9, equal_nan=True).all(1)
    return m[~igual | (m["_merge"] != "both")]


def main() -> int:
    pub, mio = rep.ESTUDIO / "tablas", rep.DATOS / "tablas/antes"
    malas, total, junto = 0, 0, []
    for t in [t + s for s in ("", "_usado") for t in TABLAS if (mio / f"{t}{s}.tsv").exists()]:
        a, b = lee(pub, t), lee(mio, t)
        a = a[a[CLAVE].apply(tuple, axis=1).isin(set(b[CLAVE].apply(tuple, axis=1)))]  # R y T55Q: solo lo que se repite; usado: solo lo congelado hoy
        d = distintas(a, b, CLAVE, CIFRAS)
        malas, total = malas + len(d), total + len(b)
        print(t, len(b), "filas; distintas:", len(d))
        if len(d):
            print(d[CLAVE + ["efecto_pub", "efecto_rep"]].to_string())
        junto.append(a.merge(b, on=CLAVE, suffixes=("_pub", "_rep")))
    for t, clave in [(t + s, k) for s in ("", "_usado") for t, k in SUELTAS.items() if (mio / f"{t}{s}.tsv").exists()]:
        a, b = lee(pub, t), lee(mio, t)
        d = distintas(a, b, clave, [c for c in a.columns if c not in clave])
        malas, total = malas + len(d), total + len(b)
        print(t, len(b), "filas; distintas:", len(d))
    j = pd.concat(junto, ignore_index=True)
    filas = [j[(j["familia"] == f) & (j["celda"] == c) & (j["tramo"] == t)].iloc[0] for f, c, t in DIEZ]
    d = pd.DataFrame(filas)[CLAVE + ["n_pub", "n_rep", "efecto_pub", "efecto_rep", "p_pub", "p_rep"]]
    d.to_csv(rep.REP / "tablas/REPRODUCE.tsv", sep="\t", index=False, float_format="%.6g")
    print(f"{total - malas} de {total} filas iguales")
    return 1 if malas else 0


if __name__ == "__main__":
    sys.exit(main())
