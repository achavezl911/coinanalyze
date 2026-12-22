"""Las cinco preguntas del banco de T49 (preregistro/A.md, familia T49-Q). El primario es el perpetuo, salvo Q5."""

from __future__ import annotations

import glob

import duckdb
import numpy as np
from a_ballena import BLOQUE, media
from lib import (
    ACTIVOS,
    BOLSAS,
    COSTE_PB,
    DATOS,
    FRICCION_PB,
    N_DIA,
    REPLICAS,
    SEMILLA,
    T0,
    TRAMOS,
    V2,
    carga,
    escribe_tsv,
    exige_preregistro,
    holm,
    minuto,
    remuestrea,
)
from puntos import W, por_ventana
from sucesos import DIA, SEMANA, Serie, azar, con_signo, eventos, repartido, sumado

TR = ("ajuste", "seleccion")
TERCIL = ("calma", "normal", "movido")


def q1(SS: dict) -> list[dict]:
    """Efecto con signo a 4 h menos AZAR, por tercil de la sigma prevista."""
    out = []
    for t in TR:
        for m in ("perpetuo", "spot"):
            y, b, k, pb, neto = [], [], [], [], []
            for a in ACTIVOS:
                S = SS[a, m]
                fund = np.concatenate([[0.0], np.cumsum(np.nan_to_num(np.asarray(carga(a, "funding_tasa"), float)))]) if m == "perpetuo" else None
                evs = eventos(S, t)
                for e, c in zip(evs, azar(S, evs, t), strict=True):
                    x = con_signo(S, e["t"], e["lado"])
                    y.append(x - media(con_signo(S, z["t"], z["lado"]) for z in c))
                    b.append(e["t"] // BLOQUE), k.append(S.tercil[e["t"] // DIA])
                    bruto = 1e4 * x * e["s"] * np.sqrt(4 / 24)
                    f = 1e4 * e["lado"] * (fund[e["t"] + 240] - fund[e["t"]]) if fund is not None else 0.0
                    pb.append(bruto), neto.append(bruto - COSTE_PB - FRICCION_PB - f)
            y, b, k, pb, neto = (np.array(z) for z in (y, b, k, pb, neto))
            for i, nom in enumerate(TERCIL):
                w = k == i
                z, g = remuestrea(y[w], b[w]), remuestrea(pb[w], b[w])
                out.append({"pregunta": "T49-Q1", "tramo": t, "tipo": m, "que": f"efecto a 4 h menos AZAR, tercil {nom} (sigmas)", "primario": 0, **z,
                            "nota": f"bruto {g['efecto']:+.1f} pb [{g['lo']:+.1f}, {g['hi']:+.1f}]; neto {np.nanmean(neto[w]):+.1f} pb"})
            z = remuestrea(y[k == 2], b[k == 2], y[k == 0], b[k == 0])
            out.append({"pregunta": "T49-Q1", "tramo": t, "tipo": m, "que": "efecto movido - calma (sigmas)", "primario": int(m == "perpetuo"), **z})
    return out


def baraja(rng: np.random.Generator, clave: np.ndarray, r: np.ndarray) -> np.ndarray:
    """r con sus valores permutados dentro de cada grupo de `clave`."""
    o, s = np.argsort(clave, kind="stable"), np.lexsort((rng.random(len(clave)), clave))
    out = np.empty_like(r)
    out[o] = r[s]
    return out


def q2(SS: dict, veces: int = 20) -> list[dict]:
    out = []
    dia_mes = (np.datetime64("2020-01-01") + np.arange(N_DIA + 1)).astype("datetime64[M]").astype(int)
    for m in ("perpetuo", "spot"):
        cuenta = {t: {k: [] for k in ("real", "a", "b", "bl", "sr", "sa", "bsr", "bsa")} for t in TR}
        for ai, a in enumerate(ACTIVOS):
            S, rng = SS[a, m], np.random.default_rng(SEMILLA + ai)
            v = S.v
            with np.errstate(invalid="ignore"):
                ok = v["valido"] & (v["Q"] > 0)
            j = np.flatnonzero(ok)
            D, r, Q, b = v["D"][j], v["r"][j], v["Q"][j], v["bruto"][j]
            g = dia_mes[j * W // DIA] * 24 + (j * W // 60) % 24
            o = np.lexsort((b, g))
            ini = np.r_[0, np.flatnonzero(np.diff(g[o])) + 1]
            tam = np.diff(np.r_[ini, len(o)])
            quin = np.empty(len(j), int)
            quin[o] = (np.arange(len(o)) - np.repeat(ini, tam)) * 5 // np.repeat(tam, tam)
            clave = g * 5 + quin
            # retorno a 4 h en sigmas de cada ventana, para mirar que pasa despues
            f4 = np.full(len(j), np.nan)
            k = (j + 1) * W + 240
            dd = k <= len(S.c)
            f4[dd] = (S.c[k[dd] - 1] - S.c[(j[dd] + 1) * W - 1]) / (S.sig[(j[dd] + 1) * W // DIA] * np.sqrt(4 / 24))
            gordo = np.abs(D) >= Q
            real = gordo & (D * r <= 0) & (D != 0)
            dia = j * W // DIA
            pa, pb, sa, na = np.zeros(N_DIA + 1), np.zeros(N_DIA + 1), np.zeros(len(j)), np.zeros(len(j))
            for _ in range(veces):
                x = gordo & (D * baraja(rng, clave, r) <= 0) & (D != 0)
                pa += np.bincount(dia[x], minlength=N_DIA + 1) / veces
                sa[x] += -np.sign(D[x]) * f4[x]
                na[x] += 1
                y = gordo & (rng.choice((-1.0, 1.0), len(D)) * r <= 0)
                pb += np.bincount(dia[y], minlength=N_DIA + 1) / veces
            rd = np.bincount(dia[real], minlength=N_DIA + 1).astype(float)
            hay = np.bincount(dia, minlength=N_DIA + 1) >= 0.9 * 288
            for t in TR:
                d = np.flatnonzero(hay[TRAMOS[t][0] // DIA:TRAMOS[t][1] // DIA]) + TRAMOS[t][0] // DIA
                c = cuenta[t]
                c["real"].append(rd[d]), c["a"].append(pa[d]), c["b"].append(pb[d]), c["bl"].append(d // 14)
                en = (dia >= TRAMOS[t][0] // DIA) & (dia < TRAMOS[t][1] // DIA - 7)
                c["sr"].append((-np.sign(D) * f4)[real & en]), c["bsr"].append(dia[real & en] // 14)
                w = en & (na > 0)
                c["sa"].append(np.c_[sa[w], na[w]]), c["bsa"].append(dia[w] // 14)
        for t in TR:
            c = {k: np.concatenate(x) for k, x in cuenta[t].items()}
            z = remuestrea(c["real"] - c["a"], c["bl"])
            z["media"], z["control"] = c["real"].mean(), c["a"].mean()
            out.append({"pregunta": "T49-Q2", "tramo": t, "tipo": m, "que": "puntos por dia y activo: reales - flujo barajado", "primario": int(m == "perpetuo"), **z})
            z = remuestrea(c["real"] - c["b"], c["bl"])
            z["media"], z["control"] = c["real"].mean(), c["b"].mean()
            out.append({"pregunta": "T49-Q2", "tramo": t, "tipo": m, "que": "puntos por dia y activo: reales - lados al azar", "primario": 0, **z})
            z = remuestrea(c["sr"], c["bsr"])
            f = np.isfinite(c["sa"][:, 0])
            z["control"] = c["sa"][f, 0].sum() / c["sa"][f, 1].sum()
            out.append({"pregunta": "T49-Q2", "tramo": t, "tipo": m, "que": "lo que pasa a 4 h tras un punto real (sigmas; control = tras uno de mentira)", "primario": 0, **z})
    return out


def q3(SS: dict) -> list[dict]:
    out = []
    horas = 18 * 60  # del punto - 6 h al punto + 18 h son las 24 h de silencio
    for m in ("perpetuo", "spot"):
        fil = {t: {k: [] for k in ("mudo", "encoge", "bl", "inv", "repR", "falso", "falsono", "tot")} for t in TR}
        por = {t: {v: [] for v in BOLSAS} for t in TR}
        for a in ACTIVOS:
            S = SS[a, m]
            v = S.v
            n = len(v["D"])
            DV = {}
            for b in BOLSAS:
                c, s = (por_ventana(carga(a, k, b, m), "suma") for k in ("compra_usd", "venta_usd"))
                DV[b] = (c - s, c + s)
            tres = (v["n_bolsas"] == 3) & v["valido"] & np.isfinite(v["Q"])
            mudos = {}
            for b in BOLSAS:
                d2 = v["D"] - DV[b][0]
                d3 = v["D"] * (1 - DV[b][1] / v["bruto"])
                with np.errstate(invalid="ignore"):
                    p2 = np.where(tres & (d2 != 0) & (d2 * v["r"] <= 0) & (np.abs(d2) >= v["Q"]), -np.sign(d2), 0).astype(int)
                    p3 = np.where(tres & (v["punto"] != 0) & (np.abs(d3) >= v["Q"]), v["punto"], 0)
                mudos[b] = (p2, p3, np.abs(d2))
            for t in TR:
                i, f = max(TRAMOS[t][0], minuto("2023-01-01")) // W, TRAMOS[t][1] // W
                w = np.arange(n)
                en = tres & (w >= i) & (w < f)
                k = np.flatnonzero(en & (v["punto"] != 0))
                x = fil[t]
                x["mudo"].append(np.mean([mudos[b][0][k] != v["punto"][k] for b in BOLSAS], axis=0))
                x["encoge"].append(np.mean([mudos[b][1][k] != v["punto"][k] for b in BOLSAS], axis=0))
                x["bl"].append(k * W // BLOQUE)
                for b in BOLSAS:
                    por[t][b].append(mudos[b][0][k] != v["punto"][k])
                x["inv"].append(np.mean([(en & (mudos[b][0] != 0) & (mudos[b][0] != v["punto"])).sum() for b in BOLSAS]) / len(k))
                # zonas que cambian de estado a las 24 h de silencio sin que nadie haya hecho nada
                for e in eventos(S, t):
                    if not en[e["j"]] or e["t"] + horas > len(S.c):
                        continue
                    T = e["t"] + horas
                    u = repartido(S, e["t"], e["hi"], e["lado"], T)[1].sum() / sumado(S, e, T)
                    for b in BOLSAS:
                        p2, _, a2 = mudos[b]
                        g = np.arange(e["j"], min(e["ult"], T // W - 1) + 1)
                        tam = a2[g[p2[g] == e["lado"]]].sum()
                        if not tam:
                            continue
                        g = np.arange(e["j"] + 1, T // W)
                        borde = np.log(v["bajo"][g]) if e["lado"] > 0 else -np.log(v["alto"][g])
                        u2 = a2[g[(p2[g] == -e["lado"]) & (borde >= e["hi"])]].sum() / tam
                        x["tot"].append(1), x["repR"].append(u > 0.5)
                        x["falso"].append(u2 > 0.5 >= u), x["falsono"].append(u > 0.5 >= u2)
        for t in TR:
            x = {k: (np.concatenate(y) if k in ("mudo", "encoge", "bl") else np.array(y, float)) for k, y in fil[t].items()}
            z = remuestrea(x["mudo"] - x["encoge"], x["bl"])
            z["media"], z["control"] = x["mudo"].mean(), x["encoge"].mean()
            uno = ", ".join(f"{b} {100 * np.concatenate(por[t][b]).mean():.0f} %" for b in BOLSAS)
            out.append({"pregunta": "T49-Q3", "tramo": t, "tipo": m, "que": "puntos perdidos al callar una bolsa - los perdidos al encoger el flujo igual",
                        "primario": int(m == "perpetuo"), **z,
                        "nota": f"perdidos por bolsa: {uno}; inventados por cada 100 reales: {100 * x['inv'].mean():.0f}; repartidas de verdad a las 24 h "
                                f"{100 * x['repR'].mean():.1f} %, falsas «mitad repartida» {100 * x['falso'].mean():.1f} %, dejan de verse repartidas "
                                f"{100 * x['falsono'].mean():.1f} % (n {len(x['tot'])} zona-bolsa)"})
    return out


def carrera(S: Serie, e: dict, fin: int, veces: float, propio: bool) -> int:
    """1 si el inventario estimado baja del 50 % antes de que el cierre llegue a `veces` s por encima; 0 si llega antes el
    precio; -1 si en 7 dias no pasa ninguna. Empate: gana el precio."""
    b = min(e["t"] + SEMANA, fin)
    _, _, c = S.espejo(e["lado"], e["t"], b)
    x = c >= e["hi"] + veces * e["s"]
    k = int(np.argmax(x)) if x.any() else -1
    tp = e["t"] + k + 1 if k >= 0 else b + 1
    ts, usd = repartido(S, e["t"], e["hi"], e["lado"], min(tp, b))
    s = 0.0
    for q, u in zip(ts, usd, strict=True):
        s += u
        if q < tp and s > 0.5 * (sumado(S, e, int(q)) if propio else e["usd0"]):
            return 1
    return 0 if k >= 0 else -1


def q4(SS: dict) -> list[dict]:
    out = []
    for t in TR:
        fin = TRAMOS[t][1]
        for m in ("perpetuo", "spot"):
            for veces in (1, 2):
                y, ctl, bl, res = [], [], [], []
                for a in ACTIVOS:
                    S = SS[a, m]
                    evs = [e for e in eventos(S, t) if e["lado"] > 0]
                    for e, c in zip(evs, azar(S, evs, t), strict=True):
                        r = carrera(S, e, fin, veces, True)
                        cr = np.array([carrera(S, z, fin, veces, False) for z in c])
                        res.append(r), y.append(r == 1), ctl.append(np.mean(cr == 1) if len(cr) else np.nan), bl.append(e["t"] // BLOQUE)
                y, ctl, res = np.array(y, float), np.array(ctl), np.array(res)
                z = remuestrea(y - ctl, np.array(bl))
                z["media"], z["control"] = y.mean(), np.nanmean(ctl)
                out.append({"pregunta": "T49-Q4", "tramo": t, "tipo": m, "que": f"P(mitad repartida antes de +{veces} sigma) - AZAR",
                            "primario": int(m == "perpetuo" and veces == 1), **z,
                            "nota": f"llega antes el precio {100 * np.mean(res == 0):.0f} %; ninguna en 7 dias {100 * np.mean(res == -1):.0f} %"})
    return out


def q5() -> list[dict]:
    con = duckdb.connect()
    con.execute(f"SET memory_limit='5GB'; SET threads=5; SET temp_directory='{DATOS}/tmp'; SET TimeZone='UTC'")
    U = np.load(DATOS / "d1_u.npz")
    nh = N_DIA * 24
    M = {}
    for a in ACTIVOS:
        u = U[f"{a}_spot_V3"]
        uh = np.repeat(u, 24)
        uh[24:][np.arange(nh - 24) % 24 < 2] = np.repeat(u[:-1], 24)[np.arange(nh - 24) % 24 < 2]  # hasta las 02Z rige el de ayer
        uh[:24] = np.nan
        fs = sorted(glob.glob(f"{V2}/histograma/bolsa=*/mercado=spot/simbolo={a}/mes=*/datos.parquet"))
        r = con.execute(
            f"SELECT (epoch(ts)::BIGINT - {int(T0.timestamp())}) // 3600 AS h, lado = 'compra' AS co, usd_desde AS d, usd_hasta AS b, sum(usd) AS usd "
            f"FROM read_parquet({fs!r}, hive_partitioning=0) WHERE tipo = 'grupo_1ms' GROUP BY 1, 2, 3, 4").fetchnumpy()
        h = np.asarray(r["h"]).astype(int)
        ok = (h >= 0) & (h < nh)
        h, co, d, b, usd = h[ok], np.asarray(r["co"])[ok].astype(bool), np.asarray(r["d"])[ok], np.asarray(r["b"])[ok], np.asarray(r["usd"])[ok]
        with np.errstate(invalid="ignore", divide="ignore"):
            f = np.clip((np.log(b) - np.log(uh[h])) / (np.log(b) - np.log(d)), 0, 1)
        gr = np.bincount(h[co], (f * usd)[co], nh)  # NaN donde no hay umbral
        tot = np.bincount(h, usd, nh)
        S = Serie(a, "spot")
        lo = np.minimum.reduceat(np.where(np.isfinite(S.l), S.l, np.inf), np.arange(0, nh * 60, 60))
        previo = np.array([np.inf] * 24 + [lo[i - 24:i].min() for i in range(24, nh)])
        sg = np.repeat(S.sig[:N_DIA], 24)
        minimo = lo <= previo + 0.25 * sg
        vale = np.isfinite(gr) & (tot > 0) & np.isfinite(sg) & np.isfinite(lo) & np.isfinite(previo)
        M[a] = (np.nan_to_num(gr), tot, minimo, vale)
    hora, dow = np.arange(nh) % 24, (np.arange(nh) // 24 + 2) % 7
    lab = dow < 5
    fr = {"fin de semana": ~lab, "madrugada CDMX": lab & (hora >= 6) & (hora < 12), "EE. UU.": lab & (hora >= 14) & (hora < 20)}
    fr = {"fin de semana + madrugada": fr["fin de semana"] | fr["madrugada CDMX"], **fr}
    bl = np.arange(nh) // (24 * 14)
    out = []
    for t in TR:
        en = (np.arange(nh) >= TRAMOS[t][0] // 60) & (np.arange(nh) < TRAMOS[t][1] // 60)
        nb = int(bl.max()) + 1
        us = np.flatnonzero(np.bincount(bl[en], minlength=nb))
        A = {}
        for f, w in fr.items():
            for a in ACTIVOS:
                gr, tot, mi, vale = M[a]
                for lado, k in (("min", mi), ("fuera", ~mi)):
                    q = en & vale & w & k
                    A[f, a, lado] = (np.bincount(bl[q], gr[q], nb)[us], np.bincount(bl[q], tot[q], nb)[us], int(q.sum()))
        rng = np.random.default_rng(SEMILLA)
        W_ = rng.multinomial(len(us), np.full(len(us), 1 / len(us)), size=REPLICAS).astype(float)
        uno = np.ones((1, len(us)))

        def raz(f: str, w: np.ndarray) -> np.ndarray:
            x = [np.log((w @ A[f, a, "min"][0]) / (w @ A[f, a, "min"][1])) - np.log((w @ A[f, a, "fuera"][0]) / (w @ A[f, a, "fuera"][1])) for a in ACTIVOS]  # noqa: B023
            return np.mean(x, axis=0)

        def cuota(f: str, lado: str) -> float:
            return 100 * float(np.mean([A[f, a, lado][0].sum() / A[f, a, lado][1].sum() for a in ACTIVOS]))  # noqa: B023

        for f in fr:
            e, reps = float(raz(f, uno)[0]), raz(f, W_)
            out.append({"pregunta": "T49-Q5", "tramo": t, "tipo": "spot", "que": f"ln(cuota de compra grande en minimos / fuera): {f}", "primario": 0,
                        "n": sum(A[f, a, "min"][2] for a in ACTIVOS), "nc": sum(A[f, a, "fuera"][2] for a in ACTIVOS), "bloques": len(us),
                        "media": cuota(f, "min"), "control": cuota(f, "fuera"), "efecto": e, "lo": np.percentile(reps, 2.5), "hi": np.percentile(reps, 97.5),
                        "p": (1 + np.sum(np.abs(reps - e) >= abs(e))) / (1 + len(reps)), "nota": "media y control = cuota en % del volumen; n = horas"})
        e = float(raz("fin de semana + madrugada", uno)[0] - raz("EE. UU.", uno)[0])
        reps = raz("fin de semana + madrugada", W_) - raz("EE. UU.", W_)
        x = next(z for z in out if z["tramo"] == t and z["que"].endswith("fin de semana + madrugada"))
        out.append({"pregunta": "T49-Q5", "tramo": t, "tipo": "spot", "que": "fin de semana y madrugada - EE. UU. (diferencia de ln)", "primario": 1, "n": x["n"], "nc": x["nc"],
                    "bloques": len(us), "efecto": e, "lo": np.percentile(reps, 2.5), "hi": np.percentile(reps, 97.5),
                    "p": (1 + np.sum(np.abs(reps - e) >= abs(e))) / (1 + len(reps))})
    return out


def main() -> None:
    exige_preregistro("A.md")
    SS = {(a, m): Serie(a, m) for a in ACTIVOS for m in ("perpetuo", "spot")}
    filas = q1(SS) + q2(SS) + q3(SS) + q4(SS) + q5()
    for t in TR:
        g = [x for x in filas if x["tramo"] == t and x["primario"]]
        assert len(g) == 5
        for x, p in zip(g, holm([x["p"] for x in g]), strict=True):
            x["p_holm"] = p
    cab = ["pregunta", "tramo", "tipo", "que", "primario", "n", "nc", "n_ef", "bloques", "media", "control", "efecto", "lo", "hi", "p", "p_holm", "nota"]
    escribe_tsv("T49_PREGUNTAS.tsv", filas, cab)
    for x in filas:
        print("\t".join(f"{x.get(k, ''):.3g}" if isinstance(x.get(k), float) else str(x.get(k, "")) for k in cab if k not in ("nc", "bloques")))


if __name__ == "__main__":
    main()
