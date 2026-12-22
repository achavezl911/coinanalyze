"""Banco T50-Q1 a Q5 (preregistro/E-quien-empuja.md). Escribe tablas/T50Q.tsv y las tablas descriptivas T50Q*_*.tsv."""
from __future__ import annotations

import sys

import numpy as np
import pandas as pd
import vara as V
from comun import (
    ACTIVOS,
    COSTE,
    SALIDA,
    TABLAS,
    a_minuto,
    anota,
    carga,
    cierra_en,
    mes_de,
    meses,
    pide,
    posiciones,
    sesion,
    sigma_diaria,
    sigma_en,
    tramo_de,
)
from empuje import DESDE, INTERCAMBIO, lider, prepara, productos, reparto, series, velas

T, SUF = pide(sys.argv[1:])
FILAS: list[dict] = []
MONEDA = {s: i for i, s in enumerate(ACTIVOS)}


def fila(hip, celda, t, r, estado="preregistrado", valor=np.nan, control=np.nan, n_ef=None, unidad="", nota="", escala=1.0, neto=None):
    """neto = V.media de lo que deja la regla en pb con sus costes (al salir o seguir, contra seguir)."""
    neto = neto or {}
    FILAS.append({"familia": "T50-Q", "hipotesis": hip, "celda": celda, "estado": estado, "tramo": t, "n": r["n"], "n_ef": r["n"] if n_ef is None else n_ef, "valor": valor, "control": control,
                  "efecto": r["x"] * escala, "li": r["li"] * escala, "ls": r["ls"] * escala, "p": r["p"], "unidad": unidad, "nota": nota, "neto": neto.get("x", np.nan), "neto_li": neto.get("li", np.nan), "neto_ls": neto.get("ls", np.nan)})


def bloques(t: str, desde: str | None = "2023-01-01") -> np.ndarray:
    return meses(t, desde)


def estrato(s: str, e, extra=0) -> np.ndarray:
    m = mes_de(e)
    return ((MONEDA[s] * 1000 + (m // 3 - 8000)) * 100 + np.asarray(extra)).astype(np.int64)


# ------------------------------------------------------------------ Q1
def q1() -> None:
    cambios = ((np.arange(256)[:, None] >> np.arange(8)) & 1).astype(bool)
    azar = np.random.default_rng(V.SEMILLA)
    casos = []
    for s in ACTIVOS:
        z, sig = prepara(s)
        v = velas(z, 5)
        n = len(v["r"]) // 48
        ok = v["ok"][: n * 48].reshape(n, 48).all(1)
        e = np.arange(n) * 240
        r, f, c = (v[k][: n * 48].reshape(n, 48) for k in ("r", "F", "S"))
        q = ok & (e >= DESDE)
        q[q] = r[q].sum(1) >= sigma_en(sig, e[q], 240)
        f, c = ((x[q] - x[q].mean(1, keepdims=True)) / x[q].std(1, keepdims=True) for x in (f, c))
        x = productos(r[q].ravel(), f.ravel(), c.ravel()).reshape(q.sum(), 8, 6, 10).sum(2)
        todas = np.stack([reparto(np.where(k[None, :, None], x[..., INTERCAMBIO], x).sum(1))["parte"] for k in cambios], 1)
        spot = 100 - todas
        p95 = np.quantile(spot, 0.95, axis=1)
        j = azar.integers(0, 256, len(spot))
        casos.append(pd.DataFrame({"s": s, "e": e[q], "spot": spot[:, 0], "p95": p95, "caso": spot[:, 0] > p95, "placebo": spot[np.arange(len(spot)), j] > p95}))
    d = pd.concat(casos, ignore_index=True)
    d["tramo"] = tramo_de(d["e"], 240)
    for t in T:
        g = d[d["tramo"] == t]
        r = V.media(g["caso"].astype(float) - g["placebo"], mes_de(g["e"]), bloques(t))
        fila("Q1 subidas de 4 h que de verdad se apoyan en contado, menos barajado", "tres monedas", t, r, valor=100 * g["caso"].mean(), control=100 * g["placebo"].mean(), n_ef=V.n_efectivo(g["e"], 240),
             unidad="puntos de %", escala=100, nota=f"parte mediana de contado {g['spot'].median():.0f} %; umbral que tumba la frase (mediana del p95 barajado) {g['p95'].median():.0f} %")
        for s, h in g.groupby("s"):
            r = V.media(h["caso"].astype(float) - h["placebo"], mes_de(h["e"]), bloques(t))
            fila("Q1 por moneda", s, t, r, "descriptivo", 100 * h["caso"].mean(), 100 * h["placebo"].mean(), unidad="puntos de %", escala=100, nota=f"parte mediana de contado {h['spot'].median():.0f} %; p95 {h['p95'].median():.0f} %")


# ------------------------------------------------------------------ Q2
def empujones(z: dict, lado: int = 1) -> tuple[np.ndarray, dict]:
    """Velas de 5 min (indice) con compra neta F + S >= 3 desviaciones de los 7 dias anteriores y ninguna en las 6 previas."""
    v = velas(z, 5)
    g = pd.Series(np.where(v["ok"], v["F"] + v["S"], np.nan))
    sd = g.shift().rolling(2016, min_periods=1600).std().to_numpy()
    alto = (lado * g.to_numpy() >= 3 * sd) & np.isfinite(sd)
    previas = pd.Series(alto.astype(float)).shift().rolling(6, min_periods=1).sum().fillna(0).to_numpy()
    v["G"] = g.to_numpy()
    return np.flatnonzero(alto & (previas == 0)), v


def q2() -> None:
    casos = []
    for s in ACTIVOS:
        z = series(s)
        k, v = empujones(z)
        k = k[(k * 5 >= DESDE) & (k + 1 < len(v["r"]))]
        p = z["p"]
        d = pd.DataFrame({"s": s, "e": k * 5, "Q": v["G"][k], "mov": (p[k * 5 + 9] - p[k * 5 - 1]) * 1e4, "ses": sesion(k * 5)})
        d["imp"] = d["mov"] / d["Q"]
        d["tramo"] = tramo_de(d["e"], 10)
        # sesion continua = tanda de medias horas seguidas con la misma etiqueta
        ini = np.r_[0, np.flatnonzero(np.diff(pd.factorize(sesion(np.arange(DESDE, len(p), 30)))[0])) + 1]
        d["tanda"] = np.searchsorted(DESDE + ini * 30, d["e"], side="right")
        d["orden"] = d.groupby("tanda").cumcount() + 1
        casos.append(d)
    d = pd.concat(casos, ignore_index=True)
    pares = d[d["orden"] == 1].merge(d[d["orden"] == 2], on=["s", "tanda"], suffixes=("1", "2"))
    razon = pares["Q2"] / pares["Q1"]
    pares = pares[(razon <= 1.5) & (razon >= 1 / 1.5) & (pares["tramo1"] == pares["tramo2"])]
    normal = d.groupby(["tramo", "s"])["imp"].mean()
    pares["d"] = (pares["imp2"] - pares["imp1"]) / normal.reindex(list(zip(pares["tramo1"], pares["s"], strict=True))).to_numpy() * 100
    for t in T:
        g = pares[pares["tramo1"] == t]
        r = V.media(g["d"], mes_de(g["e1"]), bloques(t))
        fila("Q2 impacto del segundo empujon menos el primero, misma sesion y tamano", "tres monedas", t, r, n_ef=V.n_efectivo(g["e1"], 240), unidad="% del impacto normal",
             nota=f"empujones {int((d['tramo'] == t).sum())}; impacto normal pb/MUSD " + ", ".join(f"{s} {normal[t, s]:.2f}" for s in ACTIVOS) + f"; mediana de d {g['d'].median():.1f}")


# ------------------------------------------------------------------ Q3
def grupos(y, grupo, bloque, todos, coef: dict) -> dict:
    """Combinacion lineal de las medias de varios grupos, remuestreando los mismos bloques para todos."""
    y, grupo, bloque = np.asarray(y, float), np.asarray(grupo), np.searchsorted(todos, bloque)
    w = np.vstack([np.ones(len(todos)), V.pesos(len(todos))])
    tot, n, medias = 0, 0, {}
    for g, c in coef.items():
        q = (grupo == g) & np.isfinite(y)
        with np.errstate(all="ignore"):
            m = (w @ np.bincount(bloque[q], y[q], len(todos))) / (w @ np.bincount(bloque[q], minlength=len(todos)))
        tot, n, medias[g] = tot + c * m, n + int(q.sum()), (float(m[0]), int(q.sum()))
    lo, hi, p = V._p(tot[0], tot[1:])
    return {"n": n, "x": float(tot[0]), "li": lo, "ls": hi, "p": p, "medias": medias}


def q3() -> None:
    d = []
    for s in ACTIVOS:
        b, sig = carga(s, ["c", "oi"]), sigma_diaria(s)
        e = np.arange(a_minuto("2020-09-01"), len(b["c"]) - 70, 60)  # la hora [e, e + 60)
        r = np.log(b["c"][e + 59] / b["c"][e - 1]) / sigma_en(sig, e, 60)
        oi = np.log(b["oi"][e + 64] / b["oi"][e + 4])  # foto en T = fila T + 4 de la base
        dom = pd.DatetimeIndex(V.ORIGEN + pd.to_timedelta(e, unit="min")).dayofweek.to_numpy() == 6
        ses = np.where(dom, "domingo", sesion(e))
        d.append(pd.DataFrame({"s": s, "e": e, "r": r, "baja": np.where(np.isfinite(oi), oi < 0, np.nan), "ses": ses}))
    d = pd.concat(d, ignore_index=True)
    d["tramo"] = tramo_de(d["e"], 60)
    d = d[np.isfinite(d["r"]) & np.isfinite(d["baja"])]
    d["g"] = np.where(d["r"] >= 1, "sube-", np.where(d["r"].abs() < 1, "quieta-", "cae-")) + d["ses"].astype(str)
    filas = []
    for t in T:
        g = d[d["tramo"] == t]
        todos = bloques(t, None)
        r = grupos(g["baja"], g["g"], mes_de(g["e"]), todos, {"sube-domingo": 1, "sube-eeuu": -1, "quieta-domingo": -1, "quieta-eeuu": 1})
        m = r["medias"]
        r["n"] = m["sube-domingo"][1] + m["sube-eeuu"][1]
        fila("Q3 subidas de 1 h con OI que baja: domingo menos EE. UU., descontado lo normal de cada sesion", "tres monedas", t, r, valor=100 * m["sube-domingo"][0], control=100 * m["sube-eeuu"][0],
             n_ef=V.n_efectivo(g.loc[g["g"].isin(["sube-domingo", "sube-eeuu"]), "e"], 60), unidad="puntos de %", escala=100,
             nota="; ".join(f"{k}: {100 * a:.0f} % (n {n})" for k, (a, n) in m.items()))
        for (s, k), h in g.groupby(["s", "g"]):
            filas.append({"tramo": t, "moneda": s, "grupo": k, "n": len(h), "oi_baja_%": 100 * h["baja"].mean()})
    pd.DataFrame(filas).to_csv(TABLAS / f"T50Q3_sesiones{SUF}.tsv", sep="\t", index=False, float_format="%.4g")


# ------------------------------------------------------------------ Q4
def salir_o_seguir(b: dict, e, lado, sig, avisa) -> tuple[pd.DataFrame, pd.DataFrame]:
    """avisa(e, sal) -> minuto del aviso (o -1) de cada entrada. d = neto de salir en el aviso menos neto de seguir (misma comision).

    Devuelve los casos y el control: todas las entradas vivas a cada edad entera en horas y sin aviso hasta entonces."""
    s1 = sigma_en(sig, e, 1440)
    p = posiciones(b, e, lado, s1, s1, 1440)
    ok = np.isfinite(p["pb"] + p["fund"]).to_numpy()
    e, p = e[ok], p[ok].reset_index(drop=True)
    seguir = (p["pb"] - p["fund"]).to_numpy()
    x = avisa(e, p["sal"].to_numpy())
    hay = (x > e) & (x <= p["sal"].to_numpy())
    br, fu = cierra_en(b, e[hay], lado, x[hay])
    casos = pd.DataFrame({"e": e[hay], "x": x[hay], "edad": (x - e)[hay] // 60, "d": br - fu - seguir[hay], "seguir": seguir[hay]})
    ctrl = []
    for a in range(1, 24):
        q = (e + a * 60 <= p["sal"].to_numpy()) & ~((x > e) & (x <= e + a * 60))
        br, fu = cierra_en(b, e[q], lado, e[q] + a * 60)
        ctrl.append(pd.DataFrame({"e": e[q], "x": e[q] + a * 60, "edad": a, "d": br - fu - seguir[q]}))
    return casos, pd.concat(ctrl, ignore_index=True)


def q4() -> None:
    for lado, nombre in ((1, "largos"), (-1, "cortos")):
        cas, con = [], []
        for s in ACTIVOS:
            b, sig = carga(s, ["o", "h", "l", "c", "fund"]), sigma_diaria(s)
            ind = pd.read_parquet(SALIDA / f"indicador_{s}.parquet", columns=["e", "estado"])
            h0, lid = int(ind["e"].iloc[0]), lider(ind["estado"].to_numpy())
            a_fut = np.flatnonzero((lid[1:] == 1) & (lid[:-1] == -1)) + 1  # hora en que el lider pasa de spot a futuros
            e = np.arange(DESDE + 8 * 1440, h0 + 60 * len(lid) - 1440, 240)
            e = e[lid[(e - h0) // 60] == -1]  # al entrar empujaba spot

            def avisa(e, sal, a_fut=a_fut, h0=h0):
                j = np.searchsorted(a_fut, (e - h0) // 60, side="right")
                x = np.where(j < len(a_fut), h0 + 60 * a_fut[np.minimum(j, len(a_fut) - 1)], -1)
                return np.where(x <= sal, x, -1)

            c, k = salir_o_seguir(b, e, lado, sig, avisa)
            for x in (c, k):
                x["s"], x["est"], x["mes"], x["tramo"] = s, estrato(s, x["e"], x["edad"]), mes_de(x["e"]), tramo_de(x["e"], 1440)
            cas.append(c)
            con.append(k)
        c, k = pd.concat(cas, ignore_index=True), pd.concat(con, ignore_index=True)
        for t in T:
            g, h = c[c["tramo"] == t], k[k["tramo"] == t]
            r = V.contra_estratos(g["d"], g["mes"], g["est"], h["d"], h["mes"], h["est"], bloques(t))
            fila(f"Q4 {nombre}: salir al cambiar spot a futuros menos seguir, contra salir a la misma edad", "tres monedas", t, r, "preregistrado" if lado == 1 else "descriptivo", valor=g["d"].mean(),
                 control=g["d"].mean() - r["x"], n_ef=V.n_efectivo(g["x"], 1440), unidad="pb", nota=f"edad mediana del aviso {g['edad'].median():.0f} h; seguir deja {g['seguir'].mean() - COSTE:.1f} pb netos",
                 neto=V.media(g["d"], g["mes"], bloques(t)))


# ------------------------------------------------------------------ Q5
def cuentas(s: str, hasta: int | None = None) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Dia a dia a las 00:00Z: ultimo ratio de cuentas sabido (15 min como mucho) y si pasa el percentil 90 de sus 365 dias previos."""
    r = pd.Series(carga(s, ["rcta"], hasta)["rcta"]).ffill(limit=15).to_numpy()
    e = np.arange(1440, len(r) + 1, 1440)
    x = pd.Series(r[e - 1])
    q = x.shift().rolling(365, min_periods=90).quantile(0.9).to_numpy()
    return e, x.to_numpy(), np.where(np.isfinite(q) & np.isfinite(x), x > q, np.nan)


def q5() -> None:
    for h, nom in ((1440, "1 d"), (4320, "3 d")):
        d = []
        for s in ACTIVOS:
            e, x, alto = cuentas(s)
            b = carga(s, ["o", "fund"])
            q = np.isfinite(alto) & (e + h < len(b["o"]))
            br, fu = cierra_en(b, e[q], -1, e[q] + h)
            d.append(pd.DataFrame({"s": s, "e": e[q], "alto": alto[q] == 1, "neto": br - fu - COSTE, "bruto": br, "est": estrato(s, e[q])}))
        d = pd.concat(d, ignore_index=True)
        d["tramo"] = tramo_de(d["e"], h)
        for t in T:
            g = d[(d["tramo"] == t) & np.isfinite(d["neto"])]
            a, c = g[g["alto"]], g[~g["alto"]]
            todos = bloques(t, None)
            r = V.contra_estratos(a["neto"], mes_de(a["e"]), a["est"], c["neto"], mes_de(c["e"]), c["est"], todos)
            solo = V.media(a["neto"], mes_de(a["e"]), todos)
            fila(f"Q5 corto a {nom} con muchos mas largos que cortos, contra los demas dias", "tres monedas", t, r, valor=a["neto"].mean(), control=a["neto"].mean() - r["x"], n_ef=V.n_efectivo(a["e"], h),
                 unidad="pb netos", nota=f"neto a secas {solo['x']:.0f} [{solo['li']:.0f}; {solo['ls']:.0f}]; bruto {a['bruto'].mean():.0f}; estres +2 pb: {solo['x'] - 2:.0f}", neto=solo)


if __name__ == "__main__":
    for f in (q1, q2, q3, q4, q5) if "ajuste" in T else (q1,):
        f()
        print(f.__name__, "hecho", flush=True)
    d = anota(FILAS, f"T50Q{SUF}.tsv")
    print(d.to_string(max_colwidth=200))
