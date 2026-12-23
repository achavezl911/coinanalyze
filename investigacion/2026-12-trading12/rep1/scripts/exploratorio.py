"""EXPLORATORIO, no decide nada (ENMIENDA-1.md): por que dos celdas de E1 salen sin cifra, el sorteo de Q1 sin azar, y que velas sueltas mueven a SOL.

Escribe tablas/SIN_CIFRA.tsv, tablas/Q1_EXACTO.tsv y tablas/VELAS_SUELTAS.tsv.
"""
from __future__ import annotations

import sys

import numpy as np
import pandas as pd
import rep  # antes que los modulos del estudio

# isort: split
import comun as C
import e
import empuje as E
import vara as V


def tramo(z: dict, m: int):
    v = E.velas(z, m)
    a, f = e.limites("ajuste")
    q = v["ok"] & (v["e"] >= a) & (v["e"] + m <= f)
    return {k: v[k][q] for k in ("e", "r", "F", "S")}, a, f


def parte(x: dict, a: int, f: int, bien) -> dict:
    mes = C.mes_de(x["e"])[bien]
    y = [E.tipifica(x[k][bien], mes) for k in ("r", "F", "S")]
    s = E.sumas(E.productos(*y), (x["e"][bien] - a) // e.SEMANA, int((f - a - 1) // e.SEMANA) + 1)
    s = s[s[:, 0] > 0]
    t = E.reparto(s.sum(0))["parte"]
    return {"n": int(bien.sum()), "semanas": len(s), "parte": t} | e._ic(t - 50, E.reparto(V.pesos(len(s)) @ s)["parte"] - 50)


def sin_cifra() -> None:
    filas = []
    for s in ("BTC", "ETH"):
        z = E.series(s)
        for nom in ("1h", "4h", "1d"):
            x, a, f = tramo(z, e.MARCOS[nom])
            mes = pd.Series(C.mes_de(x["e"]))
            n = mes.map(mes.value_counts())
            sola = [f"{k // 12}-{k % 12 + 1:02d}" for k in mes[n == 1]]
            for que, bien in (("como el programa", np.ones(len(n), bool)), ("sin los meses de una sola vela", (n > 1).to_numpy())):
                filas.append({"celda": f"{s} {nom}", "cuenta": que, "meses_de_una_vela": " ".join(sola)} | parte(x, a, f, bien))
    d = pd.DataFrame(filas)
    d.to_csv(rep.REP / "tablas/SIN_CIFRA.tsv", sep="\t", index=False, float_format="%.5g")
    print(d.to_string())


def q1_exacto() -> None:
    """La fraccion de los 256 repartos que pasa el percentil 95 es la misma en cada subida: 13 de 256 (los que quedan por encima del puesto 242,25)."""
    filas = []
    for b in ("antes", "nuevo"):
        d = pd.read_parquet(rep.DATOS / f"subidas-{b}.parquet")
        for t, g in d[d["tramo"].isin(["ajuste", "seleccion", "usado"])].groupby("tramo"):
            mes = C.mes_de(g["e"].to_numpy())
            r = V.media(g["caso"].astype(float) - 13 / 256, mes, C.meses(t, "2023-01-01"))
            filas.append({"cinta": b, "tramo": t, "n": len(g), "casos": int(g["caso"].sum()), "sorteo_del_programa_%": 100 * g["placebo"].mean(), "sorteo_exacto_%": 100 * 13 / 256,
                          "efecto_con_el_sorteo": 100 * (g["caso"].mean() - g["placebo"].mean()), "efecto_exacto": 100 * r["x"], "li": 100 * r["li"], "ls": 100 * r["ls"]})
    d = pd.DataFrame(filas)
    d.to_csv(rep.REP / "tablas/Q1_EXACTO.tsv", sep="\t", index=False, float_format="%.4g")
    print(d.to_string())


def velas_sueltas() -> None:
    """SOL 5 m en 2023 solo pierde dos velas, y aun asi se mueve: cuanto pesa cada una de las cinco velas con mas influencia en E1 y en E4."""
    filas = []
    for s in C.ACTIVOS:
        z = {b: E.series(s) for b in ("nuevo",)}["nuevo"]
        x, a, f = tramo(z, 5)
        y = E.productos(x["r"], x["F"], x["S"])
        todo = E.reparto(y.sum(0))
        base = np.log(todo["ls"] / todo["lf"])
        fuera = E.reparto(y.sum(0)[None] - y)  # cada vela, quitada ella sola
        inf = np.log(fuera["ls"] / fuera["lf"]) - base
        for i in np.argsort(-np.abs(np.nan_to_num(inf)))[:5]:
            filas.append({"moneda": s, "vela": str(C.a_fecha([x["e"][i]])[0])[:16], "cambio_%": 100 * float(x["r"][i]), "futuros_MUSD": float(x["F"][i]), "contado_MUSD": float(x["S"][i]),
                          "E4_todas": float(base), "E4_sin_ella": float(base + inf[i])})
    d = pd.DataFrame(filas)
    d.to_csv(rep.REP / "tablas/VELAS_SUELTAS.tsv", sep="\t", index=False, float_format="%.4g")
    print(d.to_string())


if __name__ == "__main__":
    sin_cifra()
    if sys.argv[1:] != ["corto"]:
        q1_exacto()
    velas_sueltas()
