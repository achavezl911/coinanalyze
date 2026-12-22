"""Sensibilidades EXPLORATORIAS del banco (preregistro/R-continuacion.md): no deciden nada.

- Q1_literal.tsv: las divergencias de BTC contra TODOS los pivotes confirmados de BTC del mismo lado («pivotes al azar» al pie de la letra).
- Q4_patron.tsv: cerrar el largo en una divergencia bajista contra cerrarlo en un maximo mas alto que el CVD si confirma.
"""
from __future__ import annotations

import familias as F
import lib as L
import mide as M
import mide_banco as B
import numpy as np
import pandas as pd

MARCO, M1H = "1h", 60


def q1_literal() -> pd.DataFrame:
    v = {s: B._velas(s, MARCO) for s in L.ACTIVOS}
    a = {s: F.avisos(*B.REFERENCIA, v[s], MARCO) for s in L.ACTIVOS}
    btc = a["BTC"][a["BTC"]["div"]].reset_index(drop=True)
    trozos = [pd.DataFrame({"j": L.pivotes(x) + L.K, "lado": lado}) for lado, x in ((-1, v["BTC"]["h"]), (1, -v["BTC"]["l"]))]
    piv = pd.concat(trozos, ignore_index=True)
    filas = []
    x, c = (M.con_desenlace("BTC", MARCO, d.assign(junta=B.acompanadas(d, a).astype(float), j=d["j"] + 1)) for d in (btc[["j", "lado"]], piv))
    for t in M.ABIERTOS:
        p, q = x[x["tramo"] == t], c[c["tramo"] == t]
        r = L.contra_estratos(p["junta"], p["bloque"], p["lado"], q["junta"], q["bloque"], q["lado"], np.unique(np.r_[p["bloque"], q["bloque"]]))
        filas.append({"tramo": t, "n": len(p), "n_ef": L.n_efectivo(p["e"], 10 * M1H), "por_semana": 3 * len(p) / M.semanas(t), "n_pivotes": len(q),
                      "juntas": p["junta"].mean(), "juntas_pivote_cualquiera": r["control"], "dif": r["x"], "li": r["li"], "ls": r["ls"], "p": r["p"]})
    return pd.DataFrame(filas)


def _cierres(g: dict, s: str, av: np.ndarray) -> pd.DataFrame:
    """Los largos vivos cuando llega el primer suceso de `av` (minutos ordenados): cerrar en ese minuto menos seguir, en pb."""
    e = g["e"]
    i = np.searchsorted(av, e, side="right")
    edad = np.where(i < len(av), av[np.minimum(i, len(av) - 1)], 10**9) - e
    q = np.flatnonzero(edad <= g["sal"])
    z = e[q] + edad[q]
    cerrar = (g["o"][z] / g["p"][q] - 1) * 1e4 - (g["fund"][z + 1] - g["fund"][e[q] + 1])
    t = L.a_fecha(e[q])
    trim = t.year.to_numpy() * 4 + (t.month.to_numpy() - 1) // 3
    return pd.DataFrame({"d": cerrar - g["final"][q], "e": e[q], "tramo": g["tramo"][q], "bloque": L.bloque_de(e[q], 1), "estrato": trim * 10 + L.ACTIVOS.index(s),
                         "va_ganando": g["o"][z] > g["p"][q]})


def q4_patron() -> pd.DataFrame:
    filas = []
    for k in (1, 2):
        casos, ctrl = [], []
        for s in L.ACTIVOS:
            g = B.largos_q4(s, k)
            a = F.avisos(*B.REFERENCIA, B._velas(s, MARCO), MARCO)
            a = a[a["lado"] == -1]
            for y, donde in ((a["div"], casos), (a["ctrl"], ctrl)):
                donde.append(_cierres(g, s, np.sort((a["j"][y].to_numpy() + 1) * M1H)))
        x, c = pd.concat(casos, ignore_index=True), pd.concat(ctrl, ignore_index=True)
        for t in M.ABIERTOS:
            p, q = x[x["tramo"] == t], c[c["tramo"] == t]
            todos = np.unique(np.r_[p["bloque"], q["bloque"]])
            r, d1, d2 = L.contra_estratos(p["d"], p["bloque"], p["estrato"], q["d"], q["bloque"], q["estrato"], todos), *(L.media(w["d"], w["bloque"], todos) for w in (p, q))
            filas.append({"objetivo": k, "tramo": t, "n": len(p), "n_ef": L.n_efectivo(p["e"], 1440), "n_control": len(q), "ganando": p["va_ganando"].mean(),
                          "ganando_control": q["va_ganando"].mean(), "cerrar_menos_seguir": d1["x"], "cms_li": d1["li"], "cms_ls": d1["ls"],
                          "en_maximo_confirmado": d2["x"], "emc_li": d2["li"], "emc_ls": d2["ls"], "dif": r["x"], "li": r["li"], "ls": r["ls"], "p": r["p"]})
    return pd.DataFrame(filas)


def main() -> None:
    for nombre, f in (("Q1_literal", q1_literal), ("Q4_patron", q4_patron)):
        t = f()
        M.escribe(t, nombre)
        print(t.round(3).to_string(index=False))


if __name__ == "__main__":
    main()
