"""EXPLORATORIO, no decide nada: tres comprobaciones de lectura que no estaban en ningun preregistro.

1. T53-Q1b: lo que el precio sigue mas alla del stop, con zona y sin zona, comparando solo toques a los que se llego igual de deprisa.
2. T53-Q2: la marca de cascada (el OI cae de golpe) contra las liquidaciones que capturamos nosotros. Tramo ya usado.
3. T51: el tercil de volatilidad que puede calcular `sql/operaciones.sql` con velas de 4 h contra el tercil del informe.
"""
from __future__ import annotations

import comun as C
import numpy as np
import pandas as pd
import t53

DECIDE = ("ajuste", "seleccion")


def velocidad(px: C.Precio, t: np.ndarray) -> np.ndarray:
    """Recorrido (maximo contra minimo) de los 60 minutos anteriores al minuto t, sin incluirlo, en sigmas de 1 h."""
    hi, lo = C.extremo_movil(px.b["h"], 60, False)[t], C.extremo_movil(px.b["l"], 60, True)[t]
    return np.log(hi / lo) / C.sigma_en(px.sig, t, 60)


def llegada(precios: dict, reg: C.Registro) -> None:
    tro = []
    for s, px in precios.items():
        d = t53.rejilla_doble(px, 1440, DECIDE)
        u, inv = np.unique(d["e"], return_inverse=True)
        f = t53.franjas(px, C.carga(s, ["v"])["v"], u, C.sigma_en(px.sig, u, 1440))
        orden = np.argsort(np.argsort(-f, 1, kind="stable"), 1, kind="stable")[inv]
        for k in (4, 6, 8, 10):
            j = np.where(d["lado"] == 1, 15 - k, 15 + k - 1)
            r = orden[np.arange(len(d)), j]
            g = d.assign(k=k, zona=np.where(r < 6, 1, np.where(r >= 15, 0, -1)))
            g = g[(g["zona"] >= 0) & (f[inv].sum(1) > 0)].reset_index(drop=True)
            o = C.posiciones(px, g["e"], g["lado"], np.nan, k / 10 * g["sig"], 1440)
            si = (o["res"] == -1).to_numpy()
            g, o = g[si].reset_index(drop=True), o[si].reset_index(drop=True)
            g["mas"], g["v"] = o["pasa"] / g["sig"], velocidad(px, (g["e"] + o["sal"]).to_numpy(dtype=int))
            g["edad"] = o["sal"]
            tro.append(g)
    d = pd.concat(tro, ignore_index=True)
    d = d[np.isfinite(d["v"]) & np.isfinite(d["mas"])]
    d["qv"] = d.groupby("s")["v"].transform(lambda x: pd.qcut(x, 10, labels=False))
    d["qe"] = pd.cut(d["edad"], [-1, 120, 360, 720, 1440], labels=False)
    det = []
    for tramo in DECIDE:
        g, todos = d[d["tramo"] == tramo], C.bloques(tramo)
        for nom, extra in (("como en el contraste", ()), ("misma velocidad de llegada", ("qv",)), ("misma velocidad y misma edad", ("qv", "qe"))):
            es = pd.Series(C.estratos(g["s"], g["lado"], g["k"], g["ter"], C.a_fecha(g["e"]).year, *[g[x] for x in extra]), index=g.index)
            a, b = g[g["zona"] == 1], g[g["zona"] == 0]
            r = C.contra(a["mas"], C.mes_de(a["e"]), es[a.index], b["mas"], C.mes_de(b["e"]), es[b.index], todos)
            det.append({"tramo": tramo, "comparacion": nom, "con_zona": a["mas"].mean(), "sin_zona": b["mas"].mean(), "velocidad_con_zona": a["v"].mean(), "velocidad_sin_zona": b["v"].mean(),
                        "n": r["n"], "nc": r["nc"], "diferencia_sigma": r["x"], "li": r["li"], "ls": r["ls"]})
            reg.pon("T53-X", f"Q1b_{nom.replace(' ', '_')}", tramo, r, C.n_efectivo(a["e"], 1440), "sigma_d", "lo que sigue mas alla del stop, con zona - sin zona", estado="exploratoria")
    C.escribe(pd.DataFrame(det), "X_T53_Q1b_velocidad", 4)


def cascadas(reg: C.Registro) -> None:
    liq = pd.read_parquet(C.SALIDA / "base" / "liq_propias.parquet")
    a = C.a_minuto("2026-11-19")  # despues de los huecos conocidos de la captura
    det = []
    for s in C.ACTIVOS:
        oi = C.carga(s, ["oi"])["oi"]
        z = min(len(oi), C.a_minuto("2026-12-15"))
        marca = t53.cascadas(oi)
        q = liq[(liq["activo"] == s) & (liq["i"] >= a - 60) & (liq["i"] < z)]
        usd = np.zeros(z)
        np.add.at(usd, q["i"].to_numpy(dtype=int), q["usd"].to_numpy())
        en15 = pd.Series(usd).rolling(15).sum().to_numpy()
        k = np.arange(a // 5, z // 5)
        m, x = marca[k], en15[5 * k + 4]
        ok = np.isfinite(m) & np.isfinite(x)
        m, x = m[ok] == 1, x[ok]
        tope = np.quantile(x, 0.99)
        det.append({"moneda": s, "marcas": int(ok.sum()), "en_cascada": int(m.sum()), "liq_15min_mediana_en_cascada_usd": np.median(x[m]) if m.any() else np.nan, "liq_15min_mediana_resto_usd": np.median(x[~m]),
                    "cascadas_con_liq_en_el_1pct_mayor": (x[m] >= tope).mean() if m.any() else np.nan, "del_1pct_mayor_de_liq_marcadas": m[x >= tope].mean()})
    C.escribe(pd.DataFrame(det), "X_T53_Q2_marca_cascada", 4)


def terciles(precios: dict) -> None:
    det = []
    for s, px in precios.items():
        v = C.velas(px.b, 240, ("h", "l"))
        rec = pd.Series(np.log(v["h"] / v["l"]) ** 2).rolling(6).sum()
        puesto = rec.rolling(2191, min_periods=1001).apply(lambda w: np.mean(w[:-1] < w[-1]), raw=True).to_numpy()
        e = (np.arange(len(rec)) + 1) * 240
        si = (e < px.n) & np.isfinite(puesto)
        suyo = np.digitize(puesto[si], [1 / 3, 2 / 3])
        mio = C.tercil(px.sig, e[si])
        ok = mio >= 0
        suyo, mio = suyo[ok], mio[ok]
        det.append({"moneda": s, "n": int(ok.sum()), "mismo_tercil": (suyo == mio).mean(), "tercil_opuesto": (np.abs(suyo - mio) == 2).mean(),
                    **{f"sql_{t53.TERCIL[i]}_e_informe_{t53.TERCIL[j]}": ((suyo == i) & (mio == j)).mean() for i in range(3) for j in range(3)}})
    C.escribe(pd.DataFrame(det), "X_T51_tercil_sql", 4)


def main() -> None:
    precios = {s: C.Precio(s) for s in C.ACTIVOS}
    reg = C.Registro("T53")
    llegada(precios, reg)
    cascadas(reg)
    terciles(precios)
    reg.escribe("X_contrastes")


if __name__ == "__main__":
    main()
