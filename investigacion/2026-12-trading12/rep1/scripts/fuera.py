"""Cuanto se quedo fuera de cada cifra por falta de dato, antes y ahora. Un minuto sin dato no vale 0: su vela, su hora o su caso no entra.

Corre en un brazo (REP_BRAZO) y anade sus filas a <datos>/fuera-<brazo>.tsv; `fuera.py junta` escribe tablas/FUERA.tsv y tablas/MESES.tsv.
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
import eq

rep.instala()
MIDE = {"ajuste": ("2023-01-01", "2024-01-01"), "seleccion": C.TRAMOS["seleccion"], "usado": ("2025-07-01", rep.CIEGO)}


def main() -> None:
    filas, meses = [], []

    def pon(que, s, t, posibles, con_dato):
        filas.append({"cifra": que, "moneda": s, "tramo": t, "posibles": int(posibles), "con_dato": int(con_dato), "fuera": int(posibles - con_dato),
                      "fuera_%": 100 * (posibles - con_dato) / max(posibles, 1)})

    for s in C.ACTIVOS:
        z, sig = E.prepara(s)
        ind = pd.read_parquet(C.SALIDA / f"indicador_{s}.parquet", columns=["e", "estado"])
        cinco = E.velas(z, 5)
        n = len(cinco["r"]) // 48
        ok4 = cinco["ok"][: n * 48].reshape(n, 48).all(1)
        rj = eq.carga(s, ["c", "oi"])
        h = np.arange(C.a_minuto("2020-09-01"), len(rj["c"]) - 70, 60)
        ok_oi = np.isfinite(np.log(rj["c"][h + 59] / rj["c"][h - 1]) / C.sigma_en(sig, h, 60) + np.log(rj["oi"][h + 64] / rj["oi"][h + 4]))
        e0, _x, alto = eq.cuentas(s)
        ent = np.arange(E.DESDE + 8 * 1440, int(ind["e"].iloc[-1]) - 1440, 240)
        lid = E.lider(ind["estado"].to_numpy())
        ent = ent[lid[(ent - int(ind["e"].iloc[0])) // 60] == -1]
        b = C.carga(s, ["o", "h", "l", "c", "fund"])
        s1 = C.sigma_en(sig, ent, 1440)
        sirve = np.isfinite(C.posiciones(b, ent, 1, s1, s1, 1440)[["pb", "fund"]].sum(axis=1, skipna=False)).to_numpy()
        mes = rep._mes_de_minuto(len(z["ok"]))
        for t, (d, f) in MIDE.items():
            a, w = C.a_minuto(d), C.a_minuto(f)
            pon("minutos con los seis mercados", s, t, w - a, z["ok"][a:w].sum())
            for nom, m in e.MARCOS.items():
                v = E.velas(z, m)
                q = (v["e"] >= a) & (v["e"] + m <= w)
                pon(f"E1 y E3, velas de {nom}" + (" (E4 y Q2 tambien)" if m == 5 else ""), s, t, q.sum(), v["ok"][q].sum())
            q = ((ind["e"] >= a + 60) & (ind["e"] < w)).to_numpy()
            pon("E5, horas en punto", s, t, q.sum(), (ind["estado"][q] != "sin dato").sum())
            g = np.arange(n) * 240
            q = (g >= a) & (g + 240 <= w)
            pon("T50-Q1, ventanas de 4 h", s, t, q.sum(), ok4[q].sum())
            if t == "usado":
                continue
            d0 = C.a_minuto(C.TRAMOS[t][0])
            q = (h >= d0) & (h + 60 <= w)
            pon("T50-Q3, horas desde 2020-09", s, t, q.sum(), ok_oi[q].sum())
            q = (ent >= a) & (ent + 1440 <= w)
            pon("T50-Q4, entradas con spot al mando", s, t, q.sum(), sirve[q].sum())
            q = (e0 >= d0) & (e0 + 1440 <= w)
            pon("T50-Q5, dias desde 2020", s, t, q.sum(), np.isfinite(alto[q]).sum())
        a, w = E.DESDE, C.a_minuto(rep.CIEGO)
        for m, x in pd.Series(z["ok"][a:w]).groupby(mes[a:w]):
            meses.append({"moneda": s, "mes": f"{m // 12}-{m % 12 + 1:02d}", "minutos": len(x), "con_los_seis_%": 100 * x.mean()})
    pd.DataFrame(filas).to_csv(rep.DATOS / f"fuera-{rep.BRAZO}.tsv", sep="\t", index=False, float_format="%.4g")
    pd.DataFrame(meses).to_csv(rep.DATOS / f"meses-{rep.BRAZO}.tsv", sep="\t", index=False, float_format="%.4g")


def junta() -> None:
    k = ["cifra", "moneda", "tramo"]
    d = pd.read_csv(rep.DATOS / "fuera-antes.tsv", sep="\t")
    for b in ("nuevo", "mes90"):
        d = d.merge(pd.read_csv(rep.DATOS / f"fuera-{b}.tsv", sep="\t").drop(columns="posibles"), on=k, suffixes=("", f"_{b}"))
    d = d.rename(columns={"con_dato": "con_dato_antes", "fuera": "fuera_antes", "fuera_%": "fuera_%_antes"})
    d.to_csv(rep.REP / "tablas/FUERA.tsv", sep="\t", index=False, float_format="%.4g")
    a, b = (pd.read_csv(rep.DATOS / f"meses-{x}.tsv", sep="\t") for x in ("antes", "nuevo"))
    m = a.merge(b.drop(columns="minutos"), on=["moneda", "mes"], suffixes=("_antes", "_ahora"))
    m = m[m["con_los_seis_%_ahora"] < 99.9]
    m["fuera_en_mes90"] = np.where(m["con_los_seis_%_ahora"] < 100 * rep.MINIMO_MES, "si", "no")
    m.to_csv(rep.REP / "tablas/MESES.tsv", sep="\t", index=False, float_format="%.4g")
    print(d.to_string())
    print(m.to_string())


if __name__ == "__main__":
    junta() if sys.argv[1:] == ["junta"] else main()
