"""Lo que se congela para confirmar con datos futuros: efecto, error, dias que hacen falta y fecha unica de lectura.

Escribe preregistro/CONGELADO.tsv. Regla de la fecha: el primer 1 de enero o 1 de julio en que haya (i) 12 meses de datos
desde 2026-12-23, (ii) 12 eventos si es de eventos y (iii) 80 % de potencia si el efecto de verdad fuera el 70 % del menor de los medidos.
"""
import csv
import datetime as dt
import os

import numpy as np
from lib import AQUI, RESULTADOS, escribe

DESDE = dt.date(2026, 12, 23)
ANOS = {"seleccion": 1.5, "c4": 2.18}
POR_ANO = {"CPI": 12, "NFP": 12, "PPI": 12, "FOMC": 8}
A1 = [f"CPI|{s}|0..60" for s in ("BTC", "ETH", "SOL")] + [f"NFP|{s}|0..15" for s in ("BTC", "ETH", "SOL")]
A1 += ["FOMC|BTC|0..60", "FOMC|ETH|0..60", "PPI|ETH|0..15"]


def lee(n):
    with open(f"{RESULTADOS}/{n}.tsv", encoding="utf-8") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def fecha(anos):
    lim = DESDE + dt.timedelta(days=round(365.25 * anos))
    y = lim.year
    for d in (dt.date(y, 1, 1), dt.date(y, 7, 1), dt.date(y + 1, 1, 1)):
        if d >= lim:
            return d
    raise AssertionError


def main():
    filas = []
    for grupo, fich in (("A1", "a1_volatilidad"), ("C1", "c1_familia"), ("Q56", "q56_familia"), ("B1", "b_familia")):
        for r in lee(fich):
            if not r["clase"].startswith("DESCRIPTOR") or r["mantiene"] != "si" or (grupo == "A1" and r["celda"] not in A1):
                continue
            aj, se, us = (float(r[k]) for k in ("est_aj", "est_se", "est_us"))
            ee = (float(r["hi_se"]) - float(r["lo_se"])) / 3.92
            ref = min(abs(aj), abs(se), abs(us)) * np.sign(aj)
            pot = ANOS["seleccion"] * (ee * 2.8 / (0.7 * abs(ref)))**2
            minimo = max(1.0, 12 / POR_ANO[r["celda"].split("|")[0]] if grupo == "A1" else 1.0)
            anos = max(minimo, pot)
            filas.append([grupo, r["celda"], aj, se, us, float(ref), ee, float(pot), fecha(anos).isoformat(),
                          round(int(r["n_se"]) / ANOS["seleccion"] * (fecha(anos) - DESDE).days / 365.25)])
    for r in lee("c4_externo"):
        if r["clase"] != "DESCRIPTOR":
            continue
        est, ee = float(r["est"]), (float(r["hi"]) - float(r["lo"])) / 3.92
        pot = ANOS["c4"] * (ee * 2.8 / (0.7 * abs(est)))**2
        anos = max(1.0, pot)
        filas.append(["C4", r["prueba"][:3], est, np.nan, np.nan, est, ee, float(pot), fecha(anos).isoformat(),
                      round(int(r["n"]) / ANOS["c4"] * (fecha(anos) - DESDE).days / 365.25)])
    escribe(os.path.join(AQUI, "preregistro", "CONGELADO.tsv"), ["grupo", "celda", "est_ajuste", "est_seleccion", "est_usado", "referencia",
            "error_estandar", "anos_por_potencia", "fecha_lectura", "n_esperado"], filas)
    print(len(filas))


if __name__ == "__main__":
    main()
