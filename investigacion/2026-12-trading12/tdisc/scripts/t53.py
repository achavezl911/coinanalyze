"""T53 · colas por volatilidad y banco T53-Q1..Q5 (preregistro/T53.md). Uso: t53.py [colas] [q1] [q2] [q3] [q4] [q5]; sin nada, todo."""
from __future__ import annotations

import sys

import comun as C
import numpy as np
import pandas as pd

DECIDE = ("ajuste", "seleccion")
HORIZONTES = {"1h": 60, "4h": 240, "1d": 1440}
X_DECIDE = {"1h": 0.01, "4h": 0.02, "1d": 0.05}
X_TODAS = [0.005, 0.01, 0.02, 0.03, 0.05, 0.10]
TERCIL = {0: "tranquilo", 1: "medio", 2: "movido"}


def rejilla(px: C.Precio, cada: int, fase: int = 0) -> np.ndarray:
    """Minutos de entrada con sigma, cada `cada` minutos desde las 00:00Z."""
    e = np.arange(fase, px.n, cada)
    return e[np.isfinite(C.sigma_en(px.sig, e, 1440))]


# ------------------------------------------------------------------ colas
def recorrido_max(px: C.Precio, e: np.ndarray, m: int) -> tuple[np.ndarray, np.ndarray]:
    """(sube, baja): lo mas que se alejan el maximo y el minimo de la apertura de e en m minutos (fraccion)."""
    a, b = np.full(len(e), np.nan), np.full(len(e), np.nan)
    for q, fav, con, _ in px.recorrido(e, np.ones(len(e)), m):
        a[q], b[q] = np.maximum(np.nanmax(fav, 1), 0), np.maximum(np.nanmax(con, 1), 0)
    return a, b


def perfil_horario(c: np.ndarray, dias: int = 90) -> np.ndarray:
    """[dia, clase, hora]: varianza media de esa hora en los `dias` anteriores, entre la media de todas. clase 1 = fin de semana."""
    n5 = len(c) // 5
    r2 = np.full(n5, np.nan)
    r2[1:] = np.diff(np.log(c[4: n5 * 5: 5])) ** 2
    d = n5 // 288
    h = r2[: d * 288].reshape(d, 24, 12).sum(2)
    finde = C.a_fecha(np.arange(d) * 1440).day_of_week.to_numpy() >= 5
    out = np.full((d + 1, 2, 24), np.nan)
    for i in range(dias, d + 1):
        w, f = h[i - dias: i], finde[i - dias: i]
        with np.errstate(all="ignore"):
            out[i] = np.stack([np.nanmean(w[~f], 0), np.nanmean(w[f], 0)]) / np.nanmean(w)
    return out


def sigma_hora(px: C.Precio, perfil: np.ndarray, e: np.ndarray, m: int) -> np.ndarray:
    """Sigma del horizonte con el perfil de las horas que cubre."""
    dia, k = e // 1440, max(1, m // 60)
    finde = (C.a_fecha(e).day_of_week.to_numpy() >= 5).astype(int)
    h = (e % 1440) // 60
    f = np.mean([perfil[dia, finde, (h + j) % 24] for j in range(k)], 0)
    return C.sigma_en(px.sig, e, m) * np.sqrt(f)


def tabla_casos(precios: dict, tramos=DECIDE) -> pd.DataFrame:
    """Un caso por moneda, horizonte y marca: recorrido maximo, sigma, sigma con hora y tercil."""
    out = []
    for s, px in precios.items():
        perfil = perfil_horario(px.b["c"])
        for h, m in HORIZONTES.items():
            e = rejilla(px, m)
            tr = C.tramo_de(e, m)
            e, tr = e[np.isin(tr, tramos)], tr[np.isin(tr, tramos)]
            sube, baja = recorrido_max(px, e, m)
            out.append(pd.DataFrame({"s": s, "h": h, "e": e, "tramo": tr, "x": np.maximum(sube, baja), "sube": sube, "baja": baja,
                                     "sig": C.sigma_en(px.sig, e, m), "sigh": sigma_hora(px, perfil, e, m) if m < 1440 else np.nan,
                                     "ter": C.tercil(px.sig, e)}))
    d = pd.concat(out, ignore_index=True)
    return d[np.isfinite(d["x"])].reset_index(drop=True)


def predice(d: pd.DataFrame, X: float, corte: int, a: int, z: int) -> pd.DataFrame:
    """Probabilidades de los cuatro modelos para los casos de [a, z), hechas con los casos vencidos antes de `corte`."""
    out = []
    for (_, h), g in d.groupby(["s", "h"]):
        ent = g[g["e"] + HORIZONTES[h] <= corte]
        p = g[(g["e"] >= a) & (g["e"] < z)].copy()
        if len(ent) < 30 or p.empty:
            continue
        p["y"] = (p["x"] >= X).astype(float)
        p["base"] = (ent["x"] >= X).mean()
        t = ent.groupby("ter")["x"].apply(lambda x: (x >= X).mean())
        p["tercil"] = p["ter"].map(t)
        for col, nom in (("sig", "sigma"), ("sigh", "sigma_hora")):
            r = np.sort((ent["x"] / ent[col]).dropna().to_numpy())
            q = (X / p[col]).to_numpy()
            p[nom] = np.where(np.isfinite(q) & (len(r) > 0), 1 - np.searchsorted(r, q, side="left") / max(len(r), 1), np.nan)
        out.append(p)
    return pd.concat(out)


def con_modelos(d: pd.DataFrame, X: dict | float, tramo: str) -> pd.DataFrame:
    """Predicciones de un tramo con lo que se habria sabido: por anos en el ajuste, congeladas al 2024-01-01 despues."""
    de_h = X if isinstance(X, dict) else dict.fromkeys(HORIZONTES, X)
    cortes = [("2022-01-01", "2023-01-01"), ("2023-01-01", "2024-01-01")] if tramo == "ajuste" else [C.TRAMOS[tramo]]
    out = []
    for a, z in cortes:
        fin = a if tramo == "ajuste" else "2024-01-01"
        for h, x in de_h.items():
            out.append(predice(d[d["h"] == h], x, C.a_minuto(fin), C.a_minuto(a), C.a_minuto(z)))
    return pd.concat(out, ignore_index=True)


def colas(precios: dict, reg: C.Registro, tramos=DECIDE, sufijo: str = "") -> None:
    d = tabla_casos(precios, ("ajuste", *[t for t in tramos if t != "ajuste"]))
    fiab, sesgo, brier, prob = [], [], [], []
    for tramo in tramos:
        p = con_modelos(d, X_DECIDE, tramo)
        todos = C.bloques(tramo, C.a_minuto("2022-01-01") if tramo == "ajuste" else 0)
        for h, g in p.groupby("h"):
            b = {m: (g[m] - g["y"]) ** 2 for m in ("base", "tercil", "sigma", "sigma_hora")}
            bl = C.mes_de(g["e"])
            for a, c in (("tercil", "base"), ("sigma", "base"), ("sigma_hora", "sigma")):
                if h == "1d" and a == "sigma_hora":
                    continue
                r = C.media((b[a] - b[c]).to_numpy(), bl, todos)
                reg.pon("T53", f"brier_{a}-{c}_{h}", tramo, r, C.n_efectivo(g["e"], HORIZONTES[h]), "Brier", f"P(mover > {X_DECIDE[h]:.0%}) a {h}")
            for m in b:
                if g[m].notna().any():
                    brier.append({"tramo": tramo, "h": h, "X": X_DECIDE[h], "modelo": m, "n": int(b[m].notna().sum()), "brier": b[m].mean(),
                                  "dicho": g[m].mean(), "visto": g.loc[g[m].notna(), "y"].mean()})
                    q = pd.cut(g[m], np.linspace(0, 1, 11), include_lowest=True, labels=False)
                    for k, w in g.groupby(q):
                        fiab.append({"tramo": tramo, "h": h, "modelo": m, "grupo": int(k), "n": len(w), "dicho": w[m].mean(), "visto": w["y"].mean()})
                    for t, w in g.groupby("ter"):
                        r = C.media((w["y"] - w[m]).to_numpy(), C.mes_de(w["e"]), todos)
                        sesgo.append({"tramo": tramo, "h": h, "X": X_DECIDE[h], "modelo": m, "tercil": TERCIL.get(t, "sin historia"), "n": r["n"],
                                      "n_ef": C.n_efectivo(w["e"], HORIZONTES[h]), "dicho": w[m].mean(), "visto": w["y"].mean(),
                                      "visto-dicho": r["x"], "li": r["li"], "ls": r["ls"], "calibrada": "si" if r["li"] <= 0 <= r["ls"] else "no"})
    for tramo in tramos:  # la tabla que se leeria en pantalla: frecuencia vista por moneda, horizonte, tercil y X
        for (s, h, t), w in d[(d["tramo"] == tramo) & (d["ter"] >= 0)].groupby(["s", "h", "ter"]):
            fila = {"tramo": tramo, "moneda": s, "h": h, "tercil": TERCIL[t], "n": len(w), "sigma_media_pct": 100 * w["sig"].mean()}
            for x in X_TODAS:
                fila[f"P>{x:.1%}"] = (w["x"] >= x).mean()
            prob.append(fila)
    for nom, x in (("fiabilidad", fiab), ("sesgo", sesgo), ("brier", brier), ("probabilidad", prob)):
        C.escribe(pd.DataFrame(x), f"T53_{nom}{sufijo}", 4)
    panel(precios, tramos, sufijo)


def panel(precios: dict, tramos, sufijo: str) -> None:
    """Movimiento maximo en N minutos por tercil: cuantiles en % y en sigmas (n = marcas que no se pisan)."""
    filas = []
    for s, px in precios.items():
        for m in (5, 15, 60, 240, 1440):
            e = rejilla(px, max(m, 60))
            sube, baja = recorrido_max(px, e, m)
            x, sig, ter, tr = np.maximum(sube, baja), C.sigma_en(px.sig, e, m), C.tercil(px.sig, e), C.tramo_de(e, m)
            for tramo in tramos:
                for t in (0, 1, 2):
                    k = (tr == tramo) & (ter == t) & np.isfinite(x)
                    q = [0.5, 0.9, 0.95, 0.99]
                    f = {"tramo": tramo, "moneda": s, "minutos": m, "tercil": TERCIL[t], "n": int(k.sum())}
                    if k.sum() >= 30:
                        f |= {f"p{int(100 * i)}_pct": 100 * v for i, v in zip(q, np.quantile(x[k], q), strict=True)}
                        f |= {f"p{int(100 * i)}_sig": v for i, v in zip(q, np.quantile(x[k] / sig[k], q), strict=True)}
                        f |= {"baja_p95_pct": 100 * np.quantile(baja[k], 0.95), "sube_p95_pct": 100 * np.quantile(sube[k], 0.95)}
                    filas.append(f)
    C.escribe(pd.DataFrame(filas), f"T53_panel{sufijo}", 4)


# ------------------------------------------------------------------ rejilla de cada 4 h, dos lados
def rejilla_doble(px: C.Precio, m: int, tramos=DECIDE, desde: int = 0) -> pd.DataFrame:
    e = rejilla(px, 240)
    tr = C.tramo_de(e, m)
    k = np.isin(tr, tramos) & (e >= desde)
    d = pd.DataFrame({"s": px.s, "e": e[k], "tramo": tr[k], "sig": C.sigma_en(px.sig, e[k], 1440), "ter": C.tercil(px.sig, e[k])})
    return pd.concat([d.assign(lado=1), d.assign(lado=-1)], ignore_index=True)


def franjas(px: C.Precio, vol: np.ndarray, e: np.ndarray, sig: np.ndarray, dias: int = 7) -> np.ndarray:
    """Volumen de los `dias` anteriores a cada e en 30 franjas de 0,1 sigma, de -1,5 a +1,5 sigma del precio de entrada."""
    w = dias * 1440
    tip = np.log((px.b["h"] + px.b["l"] + px.b["c"]) / 3)
    vol = np.where(np.isfinite(tip) & np.isfinite(vol), vol, 0.0)
    tip = np.where(np.isfinite(tip), tip, 1e9)
    p0, out = np.log(px.b["o"][e]), np.zeros((len(e), 30))
    rel = np.arange(-w, 0)
    for a in range(0, len(e), 400):
        q = np.arange(a, min(a + 400, len(e)))
        q = q[(e[q] >= w) & np.isfinite(p0[q])]
        if len(q) == 0:
            continue
        ix = e[q][:, None] + rel
        k = np.floor((tip[ix] - p0[q][:, None]) / sig[q][:, None] * 10 + 15)
        ok = (k >= 0) & (k < 30)
        fila = np.broadcast_to(np.arange(len(q))[:, None], k.shape)
        out[q] = np.bincount((fila[ok] * 30 + k[ok]).astype(int), vol[ix][ok], len(q) * 30).reshape(-1, 30)
    return out


def q1(precios: dict, reg: C.Registro, tramos=DECIDE) -> None:
    trozos = []
    for s, px in precios.items():
        d = rejilla_doble(px, 1440, tramos)
        u, inv = np.unique(d["e"], return_inverse=True)
        f = franjas(px, C.carga(s, ["v"])["v"], u, C.sigma_en(px.sig, u, 1440))
        orden = np.argsort(np.argsort(-f, 1, kind="stable"), 1, kind="stable")[inv]
        for k in (4, 6, 8, 10):
            j = np.where(d["lado"] == 1, 15 - k, 15 + k - 1)
            r = orden[np.arange(len(d)), j]
            g = d.assign(k=k, zona=np.where(r < 6, 1, np.where(r >= 15, 0, -1)))
            g = g[(g["zona"] >= 0) & (f[inv].sum(1) > 0)].reset_index(drop=True)
            o = C.posiciones(px, g["e"], g["lado"], np.nan, k / 10 * g["sig"], 1440)
            trozos.append(pd.concat([g, o[["res", "pasa", "pb"]]], axis=1))
    d = pd.concat(trozos, ignore_index=True)
    d["toca"] = np.where(np.isfinite(d["res"]), d["res"] == -1, np.nan)
    d["mas"] = d["pasa"] / d["sig"]
    d["est"] = C.estratos(d["s"], d["lado"], d["k"], d["ter"], C.trimestre_de(d["e"]))
    det = []
    for tramo in tramos:
        g, todos = d[d["tramo"] == tramo], C.bloques(tramo)
        for col, nom, un in (("toca", "a_tocar", "fraccion"), ("mas", "b_mas_alla", "sigma_d")):
            for s, w in [("todas", g), *g.groupby("s")]:
                a, b = w[w["zona"] == 1], w[w["zona"] == 0]
                r = C.contra(a[col], C.mes_de(a["e"]), a["est"], b[col], C.mes_de(b["e"]), b["est"], todos)
                if s == "todas":
                    reg.pon("T53-Q", f"Q1{nom}", tramo, r, C.n_efectivo(a["e"], 1440), un, "stop detras de zona fuerte - sin zona, misma distancia")
                det.append({"tramo": tramo, "medida": nom, "moneda": s, "con_zona": a[col].mean(), "sin_zona": b[col].mean(), **r})
    C.escribe(pd.DataFrame(det), "T53_Q1", 4)


def cascadas(oi: np.ndarray) -> np.ndarray:
    """Por marca de OI de 5 min (la k se conoce al cierre del minuto 5k + 4): 1 si el OI cae en 15 min mas que el p1 de 30 dias; NaN sin dato."""
    x = np.log(oi[4::5])
    d = np.full(len(x), np.nan)
    d[3:] = x[3:] - x[:-3]
    u = C.percentil_previo(d, 8640, 0.01, 4320)
    return np.where(np.isfinite(d) & np.isfinite(u), (d <= u).astype(float), np.nan)


def q2(precios: dict, reg: C.Registro, tramos=DECIDE) -> None:
    trozos = []
    for s, px in precios.items():
        d = rejilla_doble(px, 1440, tramos, C.a_minuto("2021-12-01"))
        o = C.posiciones(px, d["e"], d["lado"], np.nan, 0.5 * d["sig"], 1440)
        cas = cascadas(C.carga(s, ["oi"])["oi"])
        t = (d["e"] + o["sal"].fillna(0)).to_numpy(dtype=int)
        k = np.stack([np.minimum(t // 5 + j, len(cas) - 1) for j in range(3)])
        with np.errstate(all="ignore"):
            en = np.nanmax(np.where(np.isfinite(cas[k]), cas[k], -1), 0)
        toca = o["res"] == -1
        d["cascada"] = np.where(~np.isfinite(o["res"]), np.nan, np.where(~toca, 0.0, np.where(en < 0, np.nan, en)))
        p0 = px.b["o"][d["e"]]
        con = np.where(d["lado"] == 1, 1 - px.b["l"][t] / p0, px.b["h"][t] / p0 - 1)
        d["desliza"] = np.where(toca, (con - 0.5 * d["sig"]) / (0.5 * d["sig"]), np.nan)
        d["desliza_pb"] = np.where(toca, (con - 0.5 * d["sig"]) * 1e4, np.nan)
        d["toca"] = np.where(np.isfinite(o["res"]), toca.astype(float), np.nan)
        d["base"] = np.nanmean(cas)
        trozos.append(d)
    d = pd.concat(trozos, ignore_index=True)
    det = []
    for tramo in tramos:
        g, todos = d[d["tramo"] == tramo], C.bloques(tramo, C.a_minuto("2021-12-01"))
        w = g.pivot_table(index=["e", "lado"], columns="s", values="cascada")
        btc = g[(g["s"] == "BTC") & g["desliza"].notna()]
        for s in ("ETH", "SOL"):
            par = (w[s] - w["BTC"]).dropna()
            r = C.media(par.to_numpy(), C.mes_de(par.index.get_level_values(0)), todos)
            reg.pon("T53-Q", f"Q2a_cascada_{s}-BTC", tramo, r, C.n_efectivo(par.index.get_level_values(0), 1440), "fraccion", "P(stop tocado en cascada), pareado")
            a = g[(g["s"] == s) & g["desliza"].notna()]
            r = C.contra(a["desliza"], C.mes_de(a["e"]), C.estratos(a["ter"] + 1, (a["lado"] + 1) // 2), btc["desliza"], C.mes_de(btc["e"]),
                         C.estratos(btc["ter"] + 1, (btc["lado"] + 1) // 2), todos)
            reg.pon("T53-Q", f"Q2b_desliza_{s}-BTC", tramo, r, C.n_efectivo(a["e"], 1440), "fraccion del stop", "lo que pasa del stop en su minuto")
        for (s, la), a in [*g.groupby(["s", "lado"]), *[((s, 0), x) for s, x in g.groupby("s")]]:
            t = a[a["toca"] == 1]
            det.append({"tramo": tramo, "moneda": s, "lado": la, "n": int(a["cascada"].notna().sum()), "toca": a["toca"].mean(),
                        "toca_en_cascada": a["cascada"].mean(), "de_los_tocados_en_cascada": t["cascada"].mean(),
                        "marcas_en_cascada": a["base"].iloc[0], "n_tocados": len(t), "desliza_media_pb": t["desliza_pb"].mean(),
                        "desliza_p95_pb": t["desliza_pb"].quantile(0.95), "desliza_media_del_stop": t["desliza"].mean()})
    C.escribe(pd.DataFrame(det), "T53_Q2", 4)


def empuje(s: str, e: np.ndarray, m: int = 60, hasta: int | None = None) -> pd.DataFrame:
    """Quien empuja en los m minutos anteriores a cada marca horaria e (contiguas): z de futuros y de contado, y retorno."""
    b = C.carga(s, ["c", "dperp", "dspot"], hasta)
    ult = C.ultimo(b["c"], 5)
    d = pd.DataFrame({"e": e, "ret": np.log(ult[e] / ult[e - m])})
    for k, col in (("fut", "dperp"), ("con", "dspot")):
        x = pd.Series(C.suma_movil(b[col], m)[e])
        d["z_" + k] = x / x.shift().rolling(720, min_periods=360).std()
    va = np.sign(d["ret"])
    f, c = d["z_fut"].abs(), d["z_con"].abs()
    d["lider"] = np.select([(np.sign(d["z_fut"]) == va) & (f >= 1) & (f > c), (np.sign(d["z_con"]) == va) & (c >= 1) & (c > f)], ["futuros", "contado"], "nadie")
    d.loc[~np.isfinite(f + c + d["ret"]), "lider"] = "sin dato"
    return d


def q3(precios: dict, reg: C.Registro, tramos=DECIDE) -> None:
    trozos = []
    for s, px in precios.items():
        e = np.arange(1440, px.n, 60)
        d = empuje(s, e)
        alto, bajo = C.extremo_movil(px.b["h"], 60, False), C.extremo_movil(px.b["l"], 60, True)
        d["s"], d["sig"], d["ter"], d["tramo"] = s, C.sigma_en(px.sig, e, 60), C.tercil(px.sig, e), C.tramo_de(e, 60)
        d["antes"] = np.log(alto[e] / bajo[e]) / d["sig"]
        d = d[np.isin(d["tramo"], tramos) & np.isfinite(d["sig"]) & np.isfinite(d["antes"])].reset_index(drop=True)
        sube, baja = recorrido_max(px, d["e"].to_numpy(), 60)
        d["y"] = np.maximum(sube, baja) / d["sig"]
        aj = d[d["tramo"] == "ajuste"]
        d["quintil"] = np.searchsorted(np.nanquantile(aj["antes"], [0.2, 0.4, 0.6, 0.8]), d["antes"])
        for q in (95, 99):
            d[f"cola{q}"] = np.where(np.isfinite(d["y"]), d["y"] > np.nanquantile(aj["y"], q / 100), np.nan)
        trozos.append(d)
    d = pd.concat(trozos, ignore_index=True)
    d["est"] = C.estratos(d["s"], C.trimestre_de(d["e"]), d["quintil"], (d["e"] % 1440) // 360)
    det = []
    for tramo in tramos:
        g, todos = d[d["tramo"] == tramo], C.bloques(tramo)
        a, b = g[g["lider"] == "futuros"], g[g["lider"] == "contado"]
        for col, nom, un in (("y", "a_recorrido", "sigmas de 1 h"), ("cola95", "b_cola", "fraccion")):
            r = C.contra(a[col], C.mes_de(a["e"]), a["est"], b[col], C.mes_de(b["e"]), b["est"], todos)
            reg.pon("T53-Q", f"Q3{nom}", tramo, r, C.n_efectivo(a["e"], 60), un, "hora siguiente: empuja futuros - empuja contado")
        for (s, li), w in [*g.groupby(["s", "lider"]), *[(("todas", x), y) for x, y in g.groupby("lider")]]:
            det.append({"tramo": tramo, "moneda": s, "lider": li, "n": int(w["y"].notna().sum()), "recorrido_sig": w["y"].mean(),
                        "recorrido_pct": 100 * (w["y"] * w["sig"]).mean(), "p95_pct": 100 * (w["y"] * w["sig"]).quantile(0.95),
                        "p99_pct": 100 * (w["y"] * w["sig"]).quantile(0.99), "P>p95": w["cola95"].mean(), "P>p99": w["cola99"].mean(),
                        "recorrido_hora_anterior_sig": w["antes"].mean()})
    C.escribe(pd.DataFrame(det), "T53_Q3", 4)


def q4(precios: dict, reg: C.Registro, tramos=DECIDE) -> None:
    edades = [60, 240, 720, 1440, 4320]
    trozos = []
    for px in precios.values():
        d = rejilla_doble(px, 4320, tramos)
        mae, ret = np.full((len(d), 5), np.nan), np.full((len(d), 5), np.nan)
        for q, _, con, c in px.recorrido(d["e"], d["lado"], 4320):
            ac = np.maximum.accumulate(np.where(np.isfinite(con), con, -1), 1)
            for j, a in enumerate(edades):
                mae[q, j], ret[q, j] = np.maximum(ac[:, a - 1], 0), c[:, a - 1]
        for j, a in enumerate(edades):
            d[f"mae{a}"], d[f"ret{a}"] = mae[:, j], ret[:, j]
        trozos.append(d)
    d = pd.concat(trozos, ignore_index=True)
    for a in edades:
        s = d["sig"] * np.sqrt(a / 1440)
        d[f"dos{a}"] = np.where(d[f"mae{a}"].notna(), d[f"mae{a}"] >= 2 * s, np.nan)
        d[f"dosd{a}"] = np.where(d[f"mae{a}"].notna(), d[f"mae{a}"] >= 2 * d["sig"], np.nan)
    d["est"] = C.estratos(d["s"], (d["lado"] + 1) // 2, d["e"] % 1440)
    det = []
    for tramo in tramos:
        g, todos = d[d["tramo"] == tramo], C.bloques(tramo)
        a, b = g[g["ter"] == 2], g[g["ter"] == 0]
        for m, nom in ((1440, "a_24h"), (240, "b_4h")):
            r = C.contra(a[f"dos{m}"], C.mes_de(a["e"]), a["est"], b[f"dos{m}"], C.mes_de(b["e"]), b["est"], todos)
            reg.pon("T53-Q", f"Q4{nom}", tramo, r, C.n_efectivo(a["e"], m), "fraccion", "P(ir 2 sigmas en contra), movido - tranquilo")
        for (s, t), w in [*g[g["ter"] >= 0].groupby(["s", "ter"]), *[(("todas", x), y) for x, y in g[g["ter"] >= 0].groupby("ter")]]:
            for m in edades:
                x = w[f"mae{m}"]
                det.append({"tramo": tramo, "moneda": s, "tercil": TERCIL[t], "horas": m // 60, "n": int(x.notna().sum()),
                            "n_ef": C.n_efectivo(w["e"], m), "p50_pct": 100 * x.quantile(0.5), "p80_pct": 100 * x.quantile(0.8),
                            "p95_pct": 100 * x.quantile(0.95), "p99_pct": 100 * x.quantile(0.99),
                            "P_2sig_del_plazo": w[f"dos{m}"].mean(), "P_2sig_diarias": w[f"dosd{m}"].mean()})
    C.escribe(pd.DataFrame(det), "T53_Q4", 4)


def minimos_de_24h(px: C.Precio, hasta: int | None = None) -> np.ndarray:
    """Minuto de entrada tras cada vela de 15 min cerrada que marca el minimo de 24 h, sin otro suceso en las 12 h previas."""
    baj = px.b["l"][:hasta]
    fin = np.arange(1455, len(baj) + 1, 15)
    m15, m24 = C.extremo_movil(baj, 15, True)[fin], C.extremo_movil(baj, 1440, True)[fin - 15]
    out, libre = [], -1
    with np.errstate(invalid="ignore"):
        for e in fin[m15 < m24]:
            if e >= libre:
                out.append(e)
                libre = e + 720
    return np.array(out, dtype=np.int64)


MERCADO, LIMITE, FUERA = 5.5, 2.0, 1.5  # pb por lado; FUERA = diferencial y deslizamiento de ida y vuelta


def partida(px: C.Precio, e: np.ndarray, S: np.ndarray, m: int = 1440) -> pd.DataFrame:
    """Largo con stop a S y objetivo a S: A todo a mercado, B en tres partes de igual riesgo. Resultado neto en unidades de riesgo."""
    out = {k: np.full(len(e), np.nan) for k in ("A", "B", "B_bruto", "A_bruto", "partes", "res")}
    S = np.asarray(S, float)
    for q, fav, con, c in px.recorrido(e, np.ones(len(e)), m):
        s, n = S[q], np.arange(len(q))
        fav, con = np.where(np.isfinite(fav), fav, -1), np.where(np.isfinite(con), con, -1)

        def primero(t, n=n):
            i = np.argmax(t, 1)
            return np.where(t[n, i], i, m)

        a, b = primero(fav >= s[:, None]), primero(con >= s[:, None])
        gana, pierde = a < b, (b <= a) & (b < m)
        sal = np.where(gana, a, np.where(pierde, b, m - 1))
        ult = m - 1 - np.argmax(np.isfinite(c)[:, ::-1], 1)
        abre = px.b["o"][e[q] + sal] / px.b["o"][e[q]] - 1
        x = 1 + np.where(gana, s, np.where(pierde, np.minimum(-s, np.where(np.isfinite(abre), abre, -s)), c[n, ult]))
        fin = np.minimum(e[q] + sal + 1, px.n)

        def pata(d, comision, fuera, llena, riesgo, s=s, x=x, fin=fin, q=q):
            tam, p = riesgo / (s - d), 1 - d  # tamano en unidades de p0 para perder `riesgo` del stop a la entrada p
            ini = np.minimum(e[q] + np.where(llena < m, llena, 0) + 1, px.n)
            f = (px.fund[fin] - px.fund[np.minimum(ini, fin)]) / 1e4
            bruto = tam * (x - p)
            return bruto, bruto - tam * p * (comision + fuera) / 1e4 - tam * x * (MERCADO + FUERA / 2) / 1e4 - tam * p * f

        cero = np.zeros(len(q), dtype=int)
        br, ne = pata(0 * s, MERCADO, FUERA / 2, cero, 1.0)
        out["A_bruto"][q], out["A"][q] = br, ne
        br, ne = pata(0 * s, MERCADO, FUERA / 2, cero, 1 / 3)
        partes = np.ones(len(q))
        for k in (1, 2):
            d = k * s / 3
            ll = primero(con > d[:, None])
            hay = np.where(gana, ll < sal, ll <= sal)
            b2, n2 = pata(d, LIMITE, 0.0, ll, 1 / 3)
            br, ne, partes = br + np.where(hay, b2, 0), ne + np.where(hay, n2, 0), partes + hay
        out["B_bruto"][q], out["B"][q], out["partes"][q] = br, ne, partes
        out["res"][q] = np.where(gana, 1, np.where(pierde, -1, 0))
    return pd.DataFrame(out)


def q5(precios: dict, reg: C.Registro, tramos=DECIDE) -> None:
    trozos = []
    for s, px in precios.items():
        for que, e in (("minimo", minimos_de_24h(px)), ("todas", rejilla(px, 60))):
            tr = C.tramo_de(e, 1440)
            sig = C.sigma_en(px.sig, e, 1440)
            k = np.isin(tr, tramos) & np.isfinite(sig)
            e, sig = e[k], sig[k]
            d = partida(px, e, 0.5 * sig)
            d["s"], d["que"], d["e"], d["tramo"], d["ter"], d["pb"] = s, que, e, tr[k], C.tercil(px.sig, e), 0.5 * sig * 1e4
            trozos.append(d)
    d = pd.concat(trozos, ignore_index=True)
    d["dif"] = d["B"] - d["A"]
    d["est"] = C.estratos(d["s"], C.trimestre_de(d["e"]), d["ter"] + 1)
    det = []
    for tramo in tramos:
        g, todos = d[d["tramo"] == tramo], C.bloques(tramo)
        a, b = g[g["que"] == "minimo"], g[g["que"] == "todas"]
        r = C.media(a["dif"], C.mes_de(a["e"]), todos)
        n = C.n_efectivo(a["e"], 1440)
        reg.pon("T53-Q", "Q5a_partir-entera", tramo, r, n, "riesgos", "en el minimo de 24 h, neto, a igual riesgo total")
        r = C.contra(a["dif"], C.mes_de(a["e"]), a["est"], b["dif"], C.mes_de(b["e"]), b["est"], todos)
        reg.pon("T53-Q", "Q5b_minimo-cualquier_hora", tramo, r, n, "riesgos", "la misma diferencia, menos la de cualquier hora")
        for (que, s), w in [*g.groupby(["que", "s"]), *[((q, "todas"), y) for q, y in g.groupby("que")]]:
            ra, rb = (C.media(w[k], C.mes_de(w["e"]), todos) for k in ("A", "B"))
            det.append({"tramo": tramo, "cuando": que, "moneda": s, "n": ra["n"], "A_neto": ra["x"], "A_li": ra["li"], "A_ls": ra["ls"], "B_neto": rb["x"],
                        "B_li": rb["li"], "B_ls": rb["ls"], "A_bruto": w["A_bruto"].mean(), "B_bruto": w["B_bruto"].mean(),
                        "partes_llenas": w["partes"].mean(), "solo_una": (w["partes"] == 1).mean(), "gana": (w["res"] == 1).mean(),
                        "pierde": (w["res"] == -1).mean(), "stop_medio_pb": w["pb"].mean()})
    C.escribe(pd.DataFrame(det), "T53_Q5", 4)


def main() -> None:
    que = sys.argv[1:] or ["colas", "q1", "q2", "q3", "q4", "q5"]
    precios = {s: C.Precio(s) for s in C.ACTIVOS}
    reg = C.Registro("T53")
    for k in que:
        {"colas": colas, "q1": q1, "q2": q2, "q3": q3, "q4": q4, "q5": q5}[k](precios, reg)
        print(k, "hecho", flush=True)
    if len(que) == 6:
        d = reg.escribe("T53_contrastes")
        print(d.drop(columns=["tarea", "que", "estado", "neto"]).to_string())


if __name__ == "__main__":
    main()
