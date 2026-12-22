"""T57 · funding por bolsa, carry con las dos patas y banco T57-Q1..Q5 (preregistro/T57.md)."""
from __future__ import annotations

import comun as C
import numpy as np
import pandas as pd

DECIDE = ("ajuste", "seleccion")
COSTE_CONTADO, COSTE_CRUCE = 33.0, 24.0  # pb: 2 x (10 + 5,5) + 2 de roce; 4 x 5,5 + 2 de roce
REGLA, REGLA_CRUCE, NEUTRA = 0.0002, 0.0001, 0.0001  # tasa por 8 h
VENTANA, MINIMO = 270, 135  # pagos
TOPE_7D, TOPE_30D = 7 * 1440, 30 * 1440


class Mercado(C.Precio):
    """Precio del perpetuo y del contado, y pagos de las dos bolsas con f8 y sus extremos."""

    def __init__(self, s: str, hasta: int | None = None):
        super().__init__(s, hasta)
        self.per = C.ultimo(self.b["c"], 5)  # indice i + 1 = ultimo cierre conocido al acabar el minuto i
        self.con = C.ultimo(C.carga(s, ["cspot"], hasta)["cspot"], 5)
        self.pagos = {}
        for b in ("binance", "bybit"):
            p = C.pagos_de(s, b)
            p = p[p["i"] < self.n].reset_index(drop=True)
            self.pagos[b] = marca_extremos(p)

    def suma(self, bolsa: str, a, z) -> np.ndarray:
        """Suma de tasas de los pagos con a < minuto <= z (fraccion)."""
        p = self.pagos[bolsa]
        ac = np.r_[0, np.cumsum(p["tasa"].to_numpy())]
        i = p["i"].to_numpy()
        return ac[np.searchsorted(i, z, side="right")] - ac[np.searchsorted(i, a, side="right")]


def marca_extremos(p: pd.DataFrame) -> pd.DataFrame:
    """extremo (+1, -1, 0; NaN sin historia), mediana de los 270 pagos anteriores e inicio de episodio (sin otro igual en los 3 previos)."""
    f = p["f8"].to_numpy()
    alto, bajo, med = (C.percentil_previo(f, VENTANA, q, MINIMO) for q in (0.95, 0.05, 0.5))
    with np.errstate(invalid="ignore"):
        ex = np.where((f > alto) & (f > NEUTRA), 1.0, np.where((f < bajo) & (f < 0), -1.0, 0.0))
    p["extremo"] = np.where(np.isfinite(alto) & np.isfinite(f), ex, np.nan)
    p["mediana"] = med
    ini = np.zeros(len(p), dtype=bool)
    for s in (1, -1):
        es = (p["extremo"] == s).to_numpy()
        antes = pd.Series(es.astype(float)).shift().rolling(3, min_periods=1).max().fillna(0).to_numpy()
        ini |= es & (antes == 0)
    p["inicio"] = ini
    return p


def duraciones(p: pd.DataFrame, fin_tramo: int, tope: int) -> pd.DataFrame:
    """Por episodio que empieza en p: minuto en que f8 cruza la mediana fijada al empezar, o censura (tope o final del tramo)."""
    i, f = p["i"].to_numpy(), p["f8"].to_numpy()
    out = []
    for k in np.flatnonzero(p["inicio"].to_numpy()):
        s, m = p["extremo"].iat[k], p["mediana"].iat[k]
        lim = min(i[k] + tope, fin_tramo)
        j = np.arange(k + 1, np.searchsorted(i, lim, side="right"))
        with np.errstate(invalid="ignore"):
            v = j[f[j] <= m] if s > 0 else j[f[j] >= m]
        out.append((k, i[k], s, i[v[0]] if len(v) else lim, len(v) > 0))
    return pd.DataFrame(out, columns=["k", "i", "signo", "fin", "vuelve"])


def km(d: pd.DataFrame, q=(0.25, 0.5, 0.75, 0.9)) -> dict:
    """Cuantiles de Kaplan-Meier de la duracion en horas (NaN si la curva no llega)."""
    t = ((d["fin"] - d["i"]) / 60).to_numpy()
    v = d["vuelve"].to_numpy()
    s, curva = 1.0, []
    for x in np.unique(t[v]):
        s *= 1 - ((t == x) & v).sum() / (t >= x).sum()
        curva.append((x, s))
    return {f"p{int(100 * p)}_h": next((x for x, y in curva if y <= 1 - p), np.nan) for p in q}


def hechos(mer: dict, tramos=(*DECIDE,)) -> None:
    filas = []
    for s, m in mer.items():
        for b, p in m.pagos.items():
            ano = C.a_fecha(p["i"]).year
            for a, g in p.groupby(ano):
                f = g["f8"].dropna()
                filas.append({"moneda": s, "bolsa": b, "ano": a, "pagos": len(g), "f8_media_pct": 100 * f.mean(), "anual_pct": 100 * f.mean() * 1095,
                              "p5_pct": 100 * f.quantile(0.05), "p95_pct": 100 * f.quantile(0.95), "negativos": (f < 0).mean(),
                              "en_la_neutra": np.isclose(f, NEUTRA, atol=1e-7).mean(), "intervalo_no_8h": (g["horas"].dropna() < 7.99).mean(),
                              "sin_intervalo": int(g["horas"].isna().sum())})
    C.escribe(pd.DataFrame(filas), "T57_hechos", 4)
    dif = []
    for s, m in mer.items():
        d = comunes(m)
        for a, g in d.groupby(C.a_fecha(d["i"]).year):
            x = (g["f_bin"] - g["f_byb"]).dropna()
            dif.append({"moneda": s, "ano": a, "pagos_comunes": len(x), "dif_media_pct": 100 * x.mean(), "dif_abs_media_pct": 100 * x.abs().mean(),
                        "dif_abs_p95_pct": 100 * x.abs().quantile(0.95), "signo_distinto": (np.sign(g["f_bin"]) * np.sign(g["f_byb"]) < 0).mean(),
                        "autocorr_1_pago": x.autocorr(1), "autocorr_9_pagos": x.autocorr(9)})
    C.escribe(pd.DataFrame(dif), "T57_diferencia", 4)


def comunes(m: Mercado) -> pd.DataFrame:
    a, b = (m.pagos[x][["i", "f8", "tasa"]] for x in ("binance", "bybit"))
    d = a.merge(b, on="i", suffixes=("_bin", "_byb")).rename(columns={"f8_bin": "f_bin", "f8_byb": "f_byb"})
    return d.sort_values("i").reset_index(drop=True)


def carry(mer: dict, reg: C.Registro, tramos=DECIDE) -> None:
    tro = []
    for s, m in mer.items():
        p = m.pagos["binance"]
        i = p["i"].to_numpy()
        d = pd.DataFrame({"s": s, "i": i, "media": p["f8"].rolling(9).mean()})
        d["regla"] = np.where(d["media"].notna(), d["media"] >= REGLA, np.nan)
        for h, t in (("7d", TOPE_7D), ("30d", TOPE_30D)):
            f = np.minimum(i + t, m.n - 1)
            base = (m.con[f + 1] / m.con[i + 1] - m.per[f + 1] / m.per[i + 1]) * 1e4
            cobra = m.suma("binance", i, f) * 1e4
            ok = (i + t < m.n) & (f <= i[-1] + 480)
            d[f"funding_{h}"], d[f"base_{h}"] = np.where(ok, cobra, np.nan), np.where(ok, base, np.nan)
            d[f"neto_{h}"] = d[f"funding_{h}"] + d[f"base_{h}"] - COSTE_CONTADO
            d[f"tramo_{h}"] = C.tramo_de(i, t)
            alto = C.extremo_movil(m.b["h"], t, False)
            d[f"sube_{h}"] = np.where(ok, alto[f + 1] / m.per[i + 1] - 1, np.nan)
        tro.append(d)
    d = pd.concat(tro, ignore_index=True)
    d["est"] = C.estratos(d["s"], C.a_fecha(d["i"]).year)
    det = []
    for tramo in tramos:
        for h, t in (("7d", TOPE_7D), ("30d", TOPE_30D)):
            tri = h == "30d"
            bl = C.trimestre_de if tri else C.mes_de
            g, todos = d[d[f"tramo_{h}"] == tramo], C.bloques(tramo, trimestral=tri)
            a, b = g[g["regla"] == 1], g[g["regla"] == 0]
            y = f"neto_{h}"
            n = C.n_efectivo(a["i"], t)
            reg.pon("T57", f"carry_{h}_neto", tramo, C.media(a[y], bl(a["i"]), todos), n, "pb", "contado + corto tras funding alto, contra 0", neto=True)
            reg.pon("T57", f"carry_{h}_contra", tramo, C.contra(a[y], bl(a["i"]), a["est"], b[y], bl(b["i"]), b["est"], todos), n, "pb", "contra los demas pagos")
            for (que, s), w in [*[((q, x), y2) for q, z in (("regla", a), ("resto", b)) for x, y2 in z.groupby("s")], (("regla", "todas"), a), (("resto", "todas"), b)]:
                r = C.media(w[y], bl(w["i"]), todos)
                dias = t / 1440
                det.append({"tramo": tramo, "plazo": h, "cuando": que, "moneda": s, "n": r["n"], "n_ef": C.n_efectivo(w["i"], t), "funding_pb": w[f"funding_{h}"].mean(),
                            "base_pb": w[f"base_{h}"].mean(), "neto_pb": r["x"], "li": r["li"], "ls": r["ls"], "neto_estres_pb": r["x"] - C.ESTRES,
                            "p5_neto_pb": w[y].quantile(0.05), "gana": (w[y].dropna() > 0).mean(), "anual_sobre_capital_pct": r["x"] / 100 / 1.33 * 365 / dias,
                            "corto_3x_sin_margen": (w[f"sube_{h}"].dropna() >= 0.28).mean()})
    C.escribe(pd.DataFrame(det), "T57_carry", 4)


def cruce(mer: dict, reg: C.Registro, tramos=DECIDE) -> None:
    tro = []
    for s, m in mer.items():
        d = comunes(m)
        i = d["i"].to_numpy()
        dif = (d["f_bin"] - d["f_byb"]).rolling(9).mean()
        f = i + TOPE_7D
        ok = f <= min(m.pagos[b]["i"].iloc[-1] for b in m.pagos)
        cobra = np.sign(dif) * (m.suma("binance", i, f) - m.suma("bybit", i, f)) * 1e4
        tro.append(pd.DataFrame({"s": s, "i": i, "dif": dif, "regla": np.where(dif.notna(), dif.abs() >= REGLA_CRUCE, np.nan),
                                 "bruto": np.where(ok, cobra, np.nan), "tramo": C.tramo_de(i, TOPE_7D)}))
    d = pd.concat(tro, ignore_index=True)
    d["neto"], d["est"] = d["bruto"] - COSTE_CRUCE, C.estratos(d["s"], C.a_fecha(d["i"]).year)
    det = []
    for tramo in tramos:
        g, todos = d[d["tramo"] == tramo], C.bloques(tramo)
        a, b = g[g["regla"] == 1], g[g["regla"] == 0]
        n = C.n_efectivo(a["i"], TOPE_7D)
        reg.pon("T57", "cruce_7d_neto", tramo, C.media(a["neto"], C.mes_de(a["i"]), todos), n, "pb", "corto en la bolsa cara y largo en la barata, contra 0", neto=True)
        reg.pon("T57", "cruce_7d_contra", tramo, C.contra(a["neto"], C.mes_de(a["i"]), a["est"], b["neto"], C.mes_de(b["i"]), b["est"], todos), n, "pb", "contra los demas pagos")
        for (que, s), w in [*[((q, x), y) for q, z in (("regla", a), ("resto", b)) for x, y in z.groupby("s")], (("regla", "todas"), a), (("resto", "todas"), b)]:
            r = C.media(w["neto"], C.mes_de(w["i"]), todos)
            det.append({"tramo": tramo, "cuando": que, "moneda": s, "n": r["n"], "n_ef": C.n_efectivo(w["i"], TOPE_7D), "bruto_pb": w["bruto"].mean(), "neto_pb": r["x"],
                        "li": r["li"], "ls": r["ls"], "gana": (w["neto"].dropna() > 0).mean()})
    C.escribe(pd.DataFrame(det), "T57_cruce", 4)


def q1(mer: dict, reg: C.Registro, tramos=DECIDE) -> None:
    dur, tro = [], []
    for s, m in mer.items():
        for b, p in m.pagos.items():
            tr = C.tramo_de(p["i"])
            for tramo in tramos:
                d = duraciones(p[tr == tramo].reset_index(drop=True), C.a_minuto(C.TRAMOS[tramo][1]), TOPE_30D)
                dur.append(d.assign(s=s, bolsa=b, tramo=tramo))
        p = m.pagos["binance"]
        e = p["i"].to_numpy() + 1
        suelo = C.extremo_movil(m.b["l"], 10080, True)[e]
        des = C.extremo_movil(m.b["l"], 4320, True)
        k = e + 4320 <= m.n
        sig = des[np.minimum(e + 4320, m.n)]
        dist = np.log(m.per[e] / suelo) / C.sigma_en(m.sig, e, 1440)
        tro.append(pd.DataFrame({"s": s, "e": e, "tramo": C.tramo_de(e, 4320), "extremo": p["extremo"], "inicio": p["inicio"],
                                 "franja": np.where(np.isfinite(dist), np.digitize(dist, [0.5, 1, 1.5, 2, 3]), -1),
                                 "aguanta": np.where(k & np.isfinite(sig) & np.isfinite(suelo), sig >= suelo, np.nan)}))
    dur = pd.concat(dur, ignore_index=True)
    filas = []
    for (tramo, b, signo), g in dur.groupby(["tramo", "bolsa", "signo"]):
        for s, w in [("todas", g), *g.groupby("s")]:
            filas.append({"tramo": tramo, "bolsa": b, "extremo": "alto" if signo > 0 else "negativo", "moneda": s, "episodios": len(w),
                          "sin_volver_censurados": int((~w["vuelve"]).sum()), **km(w)})
    C.escribe(pd.DataFrame(filas), "T57_Q1_duracion", 4)
    d = pd.concat(tro, ignore_index=True)
    d = d[(d["franja"] >= 0) & (d["franja"] < 5)]
    d["est"] = C.estratos(d["s"], C.a_fecha(d["e"]).year, d["franja"])
    det = []
    for tramo in tramos:
        g, todos = d[d["tramo"] == tramo], C.bloques(tramo)
        b = g[g["extremo"] == 0]
        for signo, nom in ((1, "a_alto"), (-1, "b_negativo")):
            a = g[g["inicio"] & (g["extremo"] == signo)]
            r = C.contra(a["aguanta"], C.mes_de(a["e"]), a["est"], b["aguanta"], C.mes_de(b["e"]), b["est"], todos)
            reg.pon("T57-Q", f"Q1{nom}", tramo, r, C.n_efectivo(a["e"], 4320), "fraccion", "el minimo de 7 dias aguanta 72 h, contra pagos sin extremo")
            det.append({"tramo": tramo, "extremo": nom[2:], "aguanta": a["aguanta"].mean(), **r})
    C.escribe(pd.DataFrame(det), "T57_Q1_zona", 4)


def q2(mer: dict, reg: C.Registro, tramos=DECIDE) -> None:
    tro = []
    for s, m in mer.items():
        d = comunes(m)
        bi, by = d["f_bin"], d["f_byb"]
        ver = (bi + by) / 2
        for falta, x, otra in (("binance", bi, by), ("bybit", by, bi)):
            con_otra, con_ult = otra, (x.shift() + otra) / 2
            tro.append(pd.DataFrame({"s": s, "i": d["i"], "falta": falta, "ver": ver, "e_otra": (con_otra - ver).abs(), "e_ult": (con_ult - ver).abs(),
                                     "signo_otra": np.sign(con_otra) != np.sign(ver), "signo_ult": np.sign(con_ult) != np.sign(ver)}))
    d = pd.concat(tro, ignore_index=True).dropna()
    d["tramo"] = C.tramo_de(d["i"])
    det = []
    for tramo in tramos:
        g, todos = d[d["tramo"] == tramo], C.bloques(tramo)
        r = C.media((g["e_otra"] - g["e_ult"]) * 1e4, C.mes_de(g["i"]), todos)
        reg.pon("T57-Q", "Q2_otra-ultimo", tramo, r, C.n_efectivo(g["i"], 480), "pb por 8 h", "error de usar solo la otra bolsa - error de repetir su ultimo pago")
        for (s, f), w in [*g.groupby(["s", "falta"]), *[(("todas", x), y) for x, y in g.groupby("falta")]]:
            det.append({"tramo": tramo, "moneda": s, "falta": f, "n": len(w), "media_abs_verdad_pb": 1e4 * w["ver"].abs().mean(), "error_con_la_otra_pb": 1e4 * w["e_otra"].mean(),
                        "error_con_su_ultimo_pago_pb": 1e4 * w["e_ult"].mean(), "cambia_signo_con_la_otra": w["signo_otra"].mean(), "cambia_signo_con_su_ultimo": w["signo_ult"].mean()})
    C.escribe(pd.DataFrame(det), "T57_Q2", 4)


def q3(mer: dict, reg: C.Registro, tramos=DECIDE) -> None:
    tro = []
    for s, m in mer.items():
        d = comunes(m)
        x = (d["f_bin"] - d["f_byb"]).abs()
        e = d["i"].to_numpy() + 1
        u = C.percentil_previo(x.to_numpy(), VENTANA, 0.8, MINIMO)
        o = np.full(len(e), np.nan)
        for q, fav, con, _ in m.recorrido(e, np.ones(len(e)), 1440):
            o[q] = np.maximum(np.nanmax(fav, 1), np.nanmax(con, 1))
        tro.append(pd.DataFrame({"s": s, "e": e, "alto": np.where(np.isfinite(u) & np.isfinite(x), x > u, np.nan), "ter": C.tercil(m.sig, e),
                                 "y": o / C.sigma_en(m.sig, e, 1440), "tramo": C.tramo_de(e, 1440)}))
    d = pd.concat(tro, ignore_index=True)
    d = d[d["ter"] >= 0]
    d["est"] = C.estratos(d["s"], C.trimestre_de(d["e"]), d["ter"])
    det = []
    for tramo in tramos:
        g, todos = d[d["tramo"] == tramo], C.bloques(tramo)
        for nom, w in [("todo", g), *[(n, g[g["ter"] == t]) for t, n in enumerate(("tranquilo", "medio", "movido"))]]:
            a, b = w[w["alto"] == 1], w[w["alto"] == 0]
            r = C.contra(a["y"], C.mes_de(a["e"]), a["est"], b["y"], C.mes_de(b["e"]), b["est"], todos)
            reg.pon("T57-Q", f"Q3_{nom}", tramo, r, C.n_efectivo(a["e"], 1440), "sigma_d", "recorrido de 24 h con la diferencia entre bolsas alta - no alta")
            det.append({"tramo": tramo, "volatilidad": nom, "alta": a["y"].mean(), "no_alta": b["y"].mean(), **r})
    C.escribe(pd.DataFrame(det), "T57_Q3", 4)


def netos(m: Mercado, i: np.ndarray, z: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(corto solo, corto + contado, funding) netos en pb de entrar al cierre del minuto i y salir al del z."""
    f = m.suma("binance", i, z) * 1e4
    per, con = (m.per[z + 1] / m.per[i + 1] - 1) * 1e4, (m.con[z + 1] / m.con[i + 1] - 1) * 1e4
    return f - per - C.COSTE, f + con - per - COSTE_CONTADO, f


def q4(mer: dict, reg: C.Registro, tramos=DECIDE) -> None:
    rng = np.random.default_rng(C.SEMILLA)
    tro = []
    for s, m in mer.items():
        p = m.pagos["binance"]
        tr = C.tramo_de(p["i"])
        for tramo in tramos:
            w, lim = p[tr == tramo].reset_index(drop=True), C.a_minuto(C.TRAMOS[tramo][1])
            d = duraciones(w, lim, TOPE_7D)
            d = d[(d["signo"] > 0) & (d["vuelve"] | (d["fin"] - d["i"] == TOPE_7D))]
            normal = w.loc[w["extremo"] == 0, "i"].to_numpy()
            tri = C.trimestre_de(normal)
            for i, z in d[["i", "fin"]].to_numpy():
                a, b, f = netos(m, np.array([i]), np.array([z]))
                c = normal[(tri == C.trimestre_de([i])[0]) & (normal + (z - i) < min(lim, m.n - 1))]
                if len(c) < 5:
                    continue
                c = rng.choice(c, 20)
                ca, cb, _ = netos(m, c, c + (z - i))
                tro.append({"s": s, "tramo": tramo, "i": i, "horas": (z - i) / 60, "solo": a[0], "par": b[0], "funding": f[0], "solo_azar": np.nanmean(ca), "par_azar": np.nanmean(cb)})
    d = pd.DataFrame(tro)
    det = []
    for tramo in tramos:
        g, todos = d[d["tramo"] == tramo], C.bloques(tramo)
        n = C.n_efectivo(g["i"], g["horas"] * 60)
        for k, nom in (("solo", "a_corto_solo"), ("par", "b_corto_y_contado")):
            r = C.media(g[k], C.mes_de(g["i"]), todos)
            reg.pon("T57-Q", f"Q4{nom}_neto", tramo, r, n, "pb", "tras funding extremo, contra 0", neto=True)
            r2 = C.media(g[k] - g[f"{k}_azar"], C.mes_de(g["i"]), todos)
            reg.pon("T57-Q", f"Q4{nom}_contra", tramo, r2, n, "pb", "contra 20 entradas al azar de igual duracion")
            for s, w in [("todas", g), *g.groupby("s")]:
                det.append({"tramo": tramo, "que": nom[2:], "moneda": s, "n": int(w[k].notna().sum()), "horas_media": w["horas"].mean(), "funding_pb": w["funding"].mean(),
                            "neto_pb": w[k].mean(), "gana": (w[k].dropna() > 0).mean(), "p5_pb": w[k].quantile(0.05), "azar_neto_pb": w[f"{k}_azar"].mean()})
    C.escribe(pd.DataFrame(det), "T57_Q4", 4)


def q5(mer: dict, reg: C.Registro, tramos=DECIDE) -> None:
    tro = []
    for s, m in mer.items():
        p = m.pagos["binance"]
        p = p[(p["horas"] > 7.99) & (p["i"] >= 480)]
        e = p["i"].to_numpy() + 1
        b = C.carga(s, ["oi", "dperp", "v"], m.n)
        oi = C.ultimo(b["oi"], 15)
        ret = np.log(m.per[e] / m.per[e - 480]) / C.sigma_en(m.sig, e, 480)
        tro.append(pd.DataFrame({"s": s, "e": e, "neg": p["f8"].to_numpy() < 0, "doi": 100 * np.log(oi[e] / oi[e - 480]), "delta": C.suma_movil(b["dperp"], 480)[e] / C.suma_movil(b["v"], 480)[e],
                                 "ret": ret, "tramo": C.tramo_de(e)}))
    d = pd.concat(tro, ignore_index=True)
    d = d[np.isfinite(d["ret"]) & d["doi"].notna()]
    cortes = {s: np.nanquantile(g.loc[g["tramo"] == "ajuste", "ret"], [0.2, 0.4, 0.6, 0.8]) for s, g in d.groupby("s")}
    d["quintil"] = np.concatenate([np.searchsorted(cortes[s], g["ret"]) for s, g in d.groupby("s", sort=False)])
    d["est"] = C.estratos(d["s"], C.trimestre_de(d["e"]), d["quintil"])
    d["huella"] = np.select([(d["doi"] > 0) & (d["delta"] < 0), (d["doi"] <= 0) & (d["delta"] < 0), (d["doi"] > 0) & (d["delta"] >= 0)], ["cortos nuevos", "largos que se salen", "largos nuevos"], "cortos que cierran")
    det = []
    for tramo in tramos:
        g, todos = d[d["tramo"] == tramo], C.bloques(tramo)
        a, b = g[g["neg"]], g[~g["neg"]]
        for col, nom, un in (("doi", "a_oi", "%"), ("delta", "b_delta", "fraccion")):
            r = C.contra(a[col], C.mes_de(a["e"]), a["est"], b[col], C.mes_de(b["e"]), b["est"], todos)
            reg.pon("T57-Q", f"Q5{nom}", tramo, r, C.n_efectivo(a["e"], 480), un, "ventana de 8 h con funding negativo - no negativo, igual retorno")
        for (s, neg), w in [*g.groupby(["s", "neg"]), *[(("todas", x), y) for x, y in g.groupby("neg")]]:
            det.append({"tramo": tramo, "moneda": s, "funding": "negativo" if neg else "no negativo", "n": len(w), "doi_pct": w["doi"].mean(), "delta": w["delta"].mean(),
                        **w["huella"].value_counts(normalize=True).to_dict()})
    C.escribe(pd.DataFrame(det), "T57_Q5", 4)


def previsto(mer: dict) -> None:
    """EXPLORATORIO, tramo ya usado: cuanto falla el funding previsto que guarda produccion, contra repetir el ultimo pagado."""
    import duckdb

    ruta = "/datos/corte-produccion-20261215/predicted_funding_rate.csv.gz"
    d = duckdb.connect().execute(f"select symbol[1:3] as s, epoch(ts)::bigint // 60 as t, pfr_close as x from read_csv('{ruta}') order by 1, 2").df()
    d["i"] = d["t"] - C.ORIGEN.value // 60_000_000_000 + 5  # se conoce al cerrar su cubo de 5 min
    filas = []
    for s, m in mer.items():
        p = m.pagos["binance"]
        p = p.assign(antes=p["tasa"].shift())
        g = d[d["s"] == s]
        p = p[(p["i"] > g["i"].min() + 600) & (p["i"] <= g["i"].max())]
        for h in (1, 2, 4, 7):
            k = np.searchsorted(g["i"], p["i"] - 60 * h, side="right") - 1
            viejo = (p["i"].to_numpy() - 60 * h) - g["i"].to_numpy()[k]
            pr = np.where(viejo <= 15, g["x"].to_numpy()[k], np.nan)  # en % por 8 h, como se guarda
            e, u = np.abs(pr - 100 * p["tasa"]), np.abs(100 * (p["antes"] - p["tasa"]))
            ok = np.isfinite(e) & np.isfinite(u)
            filas.append({"moneda": s, "horas_antes": h, "n": int(ok.sum()), "error_previsto_pct": e[ok].mean(), "error_ultimo_pagado_pct": u[ok].mean(),
                          "signo_mal_previsto": (np.sign(pr) != np.sign(p["tasa"]))[ok].mean(), "signo_mal_ultimo": (np.sign(p["antes"]) != np.sign(p["tasa"]))[ok].mean()})
    C.escribe(pd.DataFrame(filas), "T57_previsto", 4)


def main() -> None:
    mer = {s: Mercado(s) for s in C.ACTIVOS}
    reg = C.Registro("T57")
    hechos(mer)
    for f in (carry, cruce, q1, q2, q3, q4, q5):
        f(mer, reg)
        print(f.__name__, "hecho", flush=True)
    previsto(mer)
    d = reg.escribe("T57_contrastes")
    print(d.drop(columns=["tarea", "que", "estado", "neto"]).to_string())


if __name__ == "__main__":
    main()
