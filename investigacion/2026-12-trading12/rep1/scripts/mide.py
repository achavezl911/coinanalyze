"""Corre los programas del estudio en el brazo REP_BRAZO y deja sus tablas en <datos>/tablas/<brazo>. No contiene ninguna cuenta propia.

  mide.py            ajuste y seleccion: E1, E3, E4, E5, T50-Q, R4 y las dos preguntas de T55 que leen el flujo de los seis mercados
  mide.py usado      tramo ya usado: solo lo que siga en ../tfluc/preregistro/CONGELADO.tsv (lo filtra comun.anota)
  mide.py foto       con REP_BRAZO=foto: solo Q3 y T55-Q1, que son las que leen el OI
"""
from __future__ import annotations

import sys

import rep  # antes que los modulos del estudio

# isort: split
import comun as C
import e
import eq
import f as F
import r

rep.instala()


def cuestionario(preguntas, fichero: str) -> None:
    eq.FILAS.clear()
    for q in preguntas:
        q()
        print(q.__name__, "hecho", flush=True)
    C.anota(eq.FILAS, fichero)


def t55() -> None:
    """T55-Q1 (OI y flujo de futuros) y T55-Q4 (empujones de los seis mercados), con las lineas de f.main que las preparan."""
    b, sig, d = F.carga("BTC", ["o", "h", "l", "c", "oi", "fund"]), C.sigma_diaria("BTC"), F.fotos()
    x = F.estados(d, "1", C.a_minuto(max(z for _, z in C.TRAMOS.values())))
    z = F.series("BTC")
    eq.FILAS.clear()
    F.q1(b, sig, x, z)
    if rep.BRAZO != "foto":
        F.q4(b, d, z)
    for y in eq.FILAS:
        y["familia"] = "T55-Q"
    C.anota(eq.FILAS, "T55Q.tsv")


def robustez() -> None:
    eq.FILAS.clear()
    r.r4()
    for y in eq.FILAS:
        y["familia"] = "R4"
    C.anota(eq.FILAS, "R.tsv")


def main() -> None:
    C.TABLAS.mkdir(parents=True, exist_ok=True)
    if rep.BRAZO == "foto":
        cuestionario([eq.q3], "T50Q.tsv")
        t55()
        return
    usado = "ajuste" not in e.T
    for g in (e.e1, e.e4, e.e5) if usado else (e.e1, e.e3, e.e4, e.e5):
        g()
        print(g.__name__, "hecho", flush=True)
    cuestionario([eq.q1] if usado else [eq.q1, eq.q2, eq.q3, eq.q4, eq.q5], f"T50Q{eq.SUF}.tsv")
    if not usado:
        robustez()
        t55()


if __name__ == "__main__":
    sys.exit(main())
