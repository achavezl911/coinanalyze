"""F7: tendencia en cada marco. Persistencia de la etiqueta (S1) y del precio (S2), confluencia (C) y descriptivos."""
from __future__ import annotations

import sys
from multiprocessing import Pool

import familias as F
import lib as L
import numpy as np
import pandas as pd
from mide import ABIERTOS, con_desenlace, escribe, resume

SERIES_AZAR = 200
CONFLUENCIAS = [("15m", "1h", "4h"), ("1h", "4h", "1d"), ("4h", "8h", "1d")]


def reflejada(v: dict, g: np.random.Generator) -> dict:
    """La misma serie con cada vela reflejada (o no) a cara o cruz respecto al cierre anterior: misma volatilidad, sin rumbo.

    Una vela sin dato sigue sin dato y no mueve la serie: la siguiente se refiere al ultimo cierre conocido.
    """
    o, h, lo, c = (np.log(v[k]) for k in "ohlc")
    hay = np.isfinite(o) & np.isfinite(h) & np.isfinite(lo) & np.isfinite(c)
    ult = np.maximum.accumulate(np.where(hay, np.arange(len(c)), 0))
    a = np.r_[o[0], c[ult][:-1]]
    s = np.where(g.random(len(c)) < 0.5, 1.0, -1.0)
    s[0] = 1.0
    nc = a[0] + np.cumsum(np.where(hay, s * (c - a), 0.0))
    na = np.r_[a[0], nc[:-1]]
    alto, bajo = np.where(s > 0, h - a, a - lo), np.where(s > 0, lo - a, a - h)
    r = {"o": na + s * (o - a), "h": na + alto, "l": na + bajo, "c": nc}
    return {**{k: np.exp(np.where(hay, x, np.nan)) for k, x in r.items()}, "ok": v["ok"]}


def _persiste(e: np.ndarray, sel: dict[str, tuple[np.ndarray, np.ndarray, int]]) -> dict[str, np.ndarray]:
    """Por tramo y bloque: [mismo estado a 10 velas, contrario, casos]."""
    out = {}
    h = L.HORIZONTE
    a, z = e[:-h].astype(int), e[h:].astype(int)
    for t, (i, bl, nb) in sel.items():
        q = (np.abs(a[i]) == 1) & (z[i] != -9)
        out[t] = np.stack([np.bincount(bl[q], (z[i] == a[i])[q], nb), np.bincount(bl[q], (z[i] == -a[i])[q], nb), np.bincount(bl[q], minlength=nb)])
    return out


def _duraciones(e: np.ndarray, e0: int, m: int, tramo: str) -> np.ndarray:
    """Velas entre un giro y el siguiente, para los giros que empiezan y acaban en el tramo (los demas, censurados)."""
    j = F.giros(e)["j"].to_numpy() + e0
    a, z = (L.a_minuto(x) // m for x in L.TRAMOS[tramo])
    q = (j[:-1] >= a) & (j[1:] < z)
    return np.diff(j)[q]


def trabajo(x: tuple[str, str]) -> dict:
    s, marco = x
    m = L.MARCOS[marco]
    v = L.velas(L.carga(s, series=["o", "h", "l", "c", "v"]), m)
    ini = int(np.argmax(v["ok"]))
    v = {k: y[ini:] for k, y in v.items()}
    n = len(v["c"])
    cierre = (np.arange(n) + ini + 1) * m
    sel, bloques = {}, {}
    for t in ABIERTOS:
        a, z = (L.a_minuto(q) for q in L.TRAMOS[t])
        i = np.flatnonzero((cierre[: n - L.HORIZONTE] > a) & (cierre[L.HORIZONTE:] <= z))
        bl = L.bloque_de(np.arange(a, z, 1440), m)
        bloques[t] = np.unique(bl)
        sel[t] = (i, np.searchsorted(bloques[t], L.bloque_de(cierre[i] - 1, m)), len(bloques[t]))
    out = {"s": s, "marco": marco, "bloques": bloques}
    g = np.random.default_rng([L.SEMILLA, L.ACTIVOS.index(s), m])
    azar = {d: {t: np.zeros((3, sel[t][2])) for t in ABIERTOS} for d in F.TENDENCIAS}
    dur_azar = {d: {t: [] for t in ABIERTOS} for d in F.TENDENCIAS}
    for _ in range(SERIES_AZAR):
        r = reflejada(v, g)
        for d, f in F.TENDENCIAS.items():
            e = f(r)
            for t, y in _persiste(e, sel).items():
                azar[d][t] += y / SERIES_AZAR
                q = _duraciones(e, ini, m, t)
                dur_azar[d][t].append(np.median(q) if len(q) else np.nan)
    for d, f in F.TENDENCIAS.items():
        e = f(v)
        dur = {t: _duraciones(e, ini, m, t) for t in ABIERTOS}
        gi = F.giros(e)
        rep = {}
        for t in ABIERTOS:
            a, z = (L.a_minuto(q) for q in L.TRAMOS[t])
            w = e[(cierre > a) & (cierre <= z)]
            w = w[w != -9]
            rep[t] = [float((w == k).mean()) if len(w) else np.nan for k in (1, 0, -1)] + [len(w) * m / 10080]
        out[d] = {"real": _persiste(e, sel), "azar": azar[d], "dur": dur, "dur_azar": {t: float(np.nanmean(dur_azar[d][t])) for t in ABIERTOS},
                  "reparto": rep, "retraso": _retraso(v, gi[cierre[gi["j"]] <= L.a_minuto(L.TRAMOS["seleccion"][1])])}
        gi["j"] += ini
        a = con_desenlace(s, marco, gi)
        a["div"], a["ctrl"] = True, False
        out[d]["avisos"] = a
    return out


def _retraso(v: dict, gi: pd.DataFrame) -> pd.DataFrame:
    """En cada giro: velas desde el extremo contrario (ultimo pivote) y lo que el precio ya recorrio (ln)."""
    n = len(v["c"])
    _, l2, il = F.ultimos_dos(v["l"], L.pivotes(-v["l"]), n)
    _, h2, ih = F.ultimos_dos(v["h"], L.pivotes(v["h"]), n)
    j, sube = gi["j"].to_numpy(), gi["lado"].to_numpy() > 0
    i = np.where(sube, il[j], ih[j])
    x = np.where(sube, np.log(v["c"][j] / l2[j]), np.log(h2[j] / v["c"][j]))
    return pd.DataFrame({"velas": np.where(i >= 0, j - i, np.nan), "ln": x})


def s1(partes: list[dict], d: str, t: str) -> dict:
    """Mejora de la persistencia sobre las series reflejadas, con bloques comunes a las monedas."""
    real = sum(p[d]["real"][t] for p in partes)
    azar = sum(p[d]["azar"][t] for p in partes)
    w = L.pesos(real.shape[1])
    with np.errstate(all="ignore"):
        bs = (w @ real[0]) / (w @ real[2]) - (w @ azar[0]) / (w @ azar[2])
    x = real[0].sum() / real[2].sum() - azar[0].sum() / azar[2].sum()
    lo, hi, p = L._p(x, bs)
    return {"n": int(real[2].sum()), "persiste": real[0].sum() / real[2].sum(), "persiste_azar": azar[0].sum() / azar[2].sum(),
            "gira": real[1].sum() / real[2].sum(), "gira_azar": azar[1].sum() / azar[2].sum(), "S1": x, "S1_li": lo, "S1_ls": hi, "p_s1": p}


def estado_a(s: str, marco: str) -> np.ndarray:
    return F.tendencia_estructura(L.velas(L.carga(s, series=["o", "h", "l", "c", "v"]), L.MARCOS[marco]))


def confluencias(avisos: dict[str, pd.DataFrame]) -> pd.DataFrame:
    filas = []
    estados = {(s, k): estado_a(s, k) for s in L.ACTIVOS for k in {q for c in CONFLUENCIAS for q in c}}
    for bajo, m1, m2 in CONFLUENCIAS:
        a = avisos[bajo].copy()
        for i, k in enumerate((m1, m2)):
            a[f"e{i}"] = [estados[s, k][e // L.MARCOS[k] - 1] for s, e in zip(a["s"], a["e"], strict=True)]
        a["y"] = a["r"] - a["r_a"]
        favor = (a["e0"] == a["lado"]) & (a["e1"] == a["lado"])
        contra = (a["e0"] == -a["lado"]) & (a["e1"] == -a["lado"])
        for t in ABIERTOS:
            q = a["tramo"] == t
            f, c = a[favor & q], a[contra & q]
            todos = np.unique(a.loc[q, "bloque"])
            es = [x["s"] + (x["lado"] > 0).map({True: "+", False: "-"}) for x in (f, c)]
            r = L.contra_estratos(f["y"], f["bloque"], es[0], c["y"], c["bloque"], es[1], todos)
            junto = []
            for s in L.ACTIVOS:
                e = np.arange(L.a_minuto(L.TRAMOS[t][0]) + 1440, L.a_minuto(L.TRAMOS[t][1]), 60)
                w = np.stack([estados[s, k][e // L.MARCOS[k] - 1] for k in (bajo, m1, m2)])
                junto.append(((w == 1).all(0) | (w == -1).all(0))[(w != -9).all(0)].mean())
            filas.append({"familia": "F7", "variante": "C", "marco": f"{bajo}+{m1}+{m2}", "tramo": t, "n": len(f), "n_contra": len(c),
                          "n_ef": min(L.n_efectivo(x["e"], 10 * L.MARCOS[bajo]) for x in (f, c)), "favor": f["y"].mean(), "contra": c["y"].mean(),
                          "dif": r["x"], "li": r["li"], "ls": r["ls"], "p": r["p"], "tp1_favor": f["tp1"].mean(), "neto1_favor": f["neto1"].mean(),
                          "tiempo_los_tres_iguales": np.mean(junto)})
    return pd.DataFrame(filas)


def anclas() -> pd.DataFrame:
    """3d y 9d: cuantas veces la etiqueta E de hoy cambia si las velas empiezan otro dia."""
    filas = []
    for marco in ("3d", "9d"):
        q = L.MARCOS[marco] // 1440
        for s in L.ACTIVOS:
            b = L.carga(s, series=["o", "h", "l", "c", "v"])
            dias = np.arange(L.a_minuto("2021-01-01"), L.a_minuto("2025-07-01"), 1440) // 1440
            e = []
            for k in range(q):
                x = F.tendencia_estructura(L.velas({a: y[k * 1440:] for a, y in b.items()}, L.MARCOS[marco]))
                e.append(x[(dias - k) // q - 1])
            e = np.stack(e)
            ok = (e != -9).all(0)
            e = e[:, ok]
            filas.append({"marco": marco, "s": s, "dias": int(ok.sum()), "todas_iguales": float((e == e[0]).all(0).mean()),
                          "alguna_contraria": float(((e == 1).any(0) & (e == -1).any(0)).mean())})
    return pd.DataFrame(filas)


def main() -> None:
    with Pool(5) as p:
        r = p.map(trabajo, [(s, k) for k in L.MARCOS for s in L.ACTIVOS], chunksize=1)
    filas, desc, e_bajo = [], [], {}
    for k in L.MARCOS:
        partes = [x for x in r if x["marco"] == k]
        for d in F.TENDENCIAS:
            a = pd.concat([x[d]["avisos"] for x in partes], ignore_index=True)
            if d == "E":
                e_bajo[k] = a
            for t in ABIERTOS:
                f = {"familia": "F7", "variante": d, "marco": k, "tramo": t}
                q = resume(a, k, t, control_b=False)
                filas.append({**f, **s1(partes, d, t), **{("avisos" if c == "n" else c): y for c, y in q.items()}})
                for x in partes:
                    w, g = x[d]["dur"][t], a[(a["s"] == x["s"]) & (a["tramo"] == t)]
                    y = s1([x], d, t)
                    m = L.MARCOS[k]
                    des = x[d]["retraso"]
                    desc.append({**f, "moneda": x["s"], "sube": x[d]["reparto"][t][0], "sin_tendencia": x[d]["reparto"][t][1], "baja": x[d]["reparto"][t][2],
                                 "giros": len(w), "giros_semana": len(w) / max(x[d]["reparto"][t][3], 1e-9), "dura_velas_p25": np.percentile(w, 25) if len(w) else np.nan,
                                 "dura_velas_mediana": np.median(w) if len(w) else np.nan, "dura_velas_p75": np.percentile(w, 75) if len(w) else np.nan,
                                 "dura_horas_mediana": np.median(w) * m / 60 if len(w) else np.nan, "dura_velas_azar": x[d]["dur_azar"][t],
                                 "persiste": y["persiste"], "persiste_azar": y["persiste_azar"], "S1": y["S1"],
                                 "retraso_velas_mediana": des["velas"].median(), "retraso_pct_mediana": 100 * des["ln"].median(),
                                 "dir_A": (g["r"] - g["r_a"]).mean(), "neto1": g["neto1"].mean()})
    t = pd.DataFrame(filas)
    c = confluencias(e_bajo)
    # Holm de la familia: S1 y S2 de cada celda calibrada en los dos tramos, y las tres confluencias
    vale = t.groupby(["variante", "marco"])["n_ef"].transform("min") >= 30
    vale_c = c.groupby("marco")["n_ef"].transform("min") >= 30
    for q in ("h_s1", "h_s2"):
        t[q] = np.nan
    c["h"] = np.nan
    for tr in ABIERTOS:
        i, j = t.index[vale & (t["tramo"] == tr)], c.index[vale_c & (c["tramo"] == tr)]
        p = L.holm(np.r_[t.loc[i, "p_s1"], t.loc[i, "p_dir"], c.loc[j, "p"]])
        t.loc[i, "h_s1"], t.loc[i, "h_s2"], c.loc[j, "h"] = p[: len(i)], p[len(i): 2 * len(i)], p[2 * len(i):]
    t["calibrada"], c["calibrada"] = vale, vale_c
    escribe(t.drop(columns=["p_mag"]), "F7")
    escribe(c, "F7_confluencia")
    escribe(pd.DataFrame(desc), "F7_descriptivo")
    escribe(anclas(), "F7_anclas")


if __name__ == "__main__":
    sys.exit(main())
