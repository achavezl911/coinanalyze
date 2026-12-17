"""T41 · analisis (preregistro.md, secciones 3 a 5) sobre lo que deja extrae.py en /datos/investigacion/fable-1216/t41/p2.
uso: analiza.py --hasta AAAA-MM-DD --salida <dir> [--reps 10000]
Con --hasta 2025-06-30 no se lee nada del sellado (depuracion); con 2026-11-12 se anade el sellado (una vez)."""
import argparse
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, "/home/impl/wt-fable-investigacion/investigacion/2026-12/scripts")
from lib_medidas import bootstrap_bloques, holm, ic95, p_bilateral  # noqa: E402

P = "/datos/investigacion/fable-1216/t41"
EPOCA = pd.Timestamp("1970-01-01")
SERIES = [(b, m, s) for b in ("binance", "bybit", "okx") for m in ("perpetuo", "spot") for s in ("BTC", "ETH", "SOL")]
PRINCIPALES = [s for s in SERIES if s[0] == "binance" or s[1] == "perpetuo"]
TIPOS = {"S": "ejecucion", "M": "grupo_1ms"}
DEFS = ("a", "b", "c1", "c24", "d", "dg", "e")
SUELO = 50_000.0


def dia(x):
    return (pd.Timestamp(x) - EPOCA).days


TRAMOS = {"ajuste": (dia("2020-01-01"), dia("2023-12-31")), "seleccion": (dia("2024-01-01"), dia("2025-06-30")),
          "ajuste+seleccion": (dia("2020-01-01"), dia("2025-06-30")), "sellado": (dia("2025-07-01"), dia("2026-11-12"))}


def nombre(s):
    return "_".join(s)


def carga(s, hasta):
    """Por tipo, una tabla diaria con eventos, volumen, validez por definicion y umbrales; y la tabla horaria de c."""
    n = nombre(s)
    dias = pd.read_parquet(f"{P}/p2/{n}_dias.parquet")
    horas = pd.read_parquet(f"{P}/p2/{n}_horas.parquet")
    ev = pd.read_parquet(f"{P}/p2/{n}_eventos.parquet")
    horas = horas[horas["h"] < (hasta + 1) * 24].copy()
    dias = dias[(dias["d"] <= hasta) & (dias["d"] >= horas["h"].min() // 24)].copy()
    horas["d"] = horas["h"] // 24
    horas["delta_prev"] = horas["delta"].shift(1)
    out = {}
    for c, t in TIPOS.items():
        H = horas.merge(ev[ev["tipo"] == t].drop(columns="tipo"), on="h", how="left")
        cols = [x for x in H.columns if x[:2] in ("n_", "u_") or x[:3] in ("uc_", "uv_")]
        H[cols] = H[cols].fillna(0.0)
        hd = H["delta"].notna()
        H["absdelta"] = H["delta"].abs()
        for X in DEFS:
            H["an_" + X] = (H["uc_" + X] - H["uv_" + X]).abs().where(hd)
        for X in ("a", "c1"):
            H["cp_" + X] = np.where(H["delta"] > 0, H["uc_" + X], H["uv_" + X])
            H["cp_" + X] = H["cp_" + X].where(hd & (H["delta"] != 0))
            H["cd_" + X] = (H["uc_" + X] + H["uv_" + X]).where(hd & (H["delta"] != 0))
            pv = H["delta_prev"].notna() & (H["delta_prev"] != 0)
            H["pp_" + X] = pd.Series(np.where(H["delta_prev"] > 0, H["uc_" + X], H["uv_" + X]), index=H.index).where(pv)
            H["pd_" + X] = (H["uc_" + X] + H["uv_" + X]).where(pv)
        for X in ("c1", "c24"):
            H["med_" + X] = (H[X] >= SUELO).astype(float)
        agg = {x: "sum" for x in cols + ["absdelta", "volumen_usd", "med_c1", "med_c24"]
               + [p + X for X in DEFS for p in ("an_",)] + [p + X for X in ("a", "c1") for p in ("cp_", "cd_", "pp_", "pd_")]}
        agg["cierre"] = "last"
        agg["c1"] = "median"
        agg["c24"] = "median"
        D = H.groupby("d").agg(agg).reset_index().merge(dias, on="d", how="right").sort_values("d").reset_index(drop=True)
        presente = D["hist_n" + c] > 0
        base = D["valido"] & presente
        D["val_a"] = base
        D["val_b"] = base
        D["val_c1"] = base & (D["med_c1"] == 24)
        D["val_c24"] = base & (D["med_c24"] == 24)
        for X in ("d", "dg"):
            D["thr_" + X] = np.round(2.0 ** (D[f"k_{X}{c}"] / 2))
            D["val_" + X] = base & (D["thr_" + X] >= SUELO)
        D["thr_e"] = 10 ** (D["cubo_e" + c] / 20)
        D["val_e"] = base & D["cubo_e" + c].notna()
        D["thr_a"], D["thr_b"], D["thr_c1"], D["thr_c24"] = 1e6, 5e5, D["c1"], D["c24"]
        D["vol"] = D["volumen_usd"]
        for X in DEFS:
            D["pct_" + X] = 100 * D["u_" + X] / D["vol"]
        D["ano"] = (EPOCA + pd.to_timedelta(D["d"], unit="D")).dt.year
        D["mes"] = (EPOCA + pd.to_timedelta(D["d"], unit="D")).dt.strftime("%Y-%m")
        out[c] = D
    # la del ultimo tipo (M): los umbrales c y el delta no dependen del tipo; hist_nM = 0 -> dia sin grupos (ausente)
    out["H"] = H.merge(dias[["d", "hist_nM"]], on="d", how="left")
    out["HS"] = horas.merge(ev[ev["tipo"] == "ejecucion"].drop(columns="tipo"), on="h", how="left")
    return out


def fila_frec(D, X, m):
    v = D["val_" + X] & m
    nv = int(v.sum())
    r = {"dias_calendario": int(m.sum()), "dias_validos_serie": int((D["valido"] & m).sum()), "n_efectivo": nv}
    r["pct_medible"] = 100 * nv / max(1, r["dias_validos_serie"])
    if nv == 0:
        return r
    n = D.loc[v, "n_" + X].to_numpy()
    p = D.loc[v, "pct_" + X].to_numpy()
    r.update(ev_dia=n.mean(), ev_p5=np.percentile(n, 5), ev_p95=np.percentile(n, 95), pct_dias_cero=100 * (n == 0).mean(),
             pct_vol=100 * D.loc[v, "u_" + X].sum() / D.loc[v, "vol"].sum(),
             cv_n=n.std() / n.mean() if n.mean() > 0 else np.nan, cv_pct=p.std() / p.mean() if p.mean() > 0 else np.nan,
             pct_delta=100 * D.loc[v, "an_" + X].sum() / D.loc[v, "absdelta"].sum() if D.loc[v, "absdelta"].sum() > 0 else np.nan,
             umbral_mediano=D.loc[v, "thr_" + X].median())
    return r


def estab_umbral(D, c, m, nom):
    """Estabilidad del umbral dentro de un tramo: d y dg (lunes), e (lunes y diario), c (horario, via mediana diaria)."""
    filas = []
    lunes = (D["d"] % 7 == 4) & m
    for X, col, paso in (("d", f"k_d{c}", 0.5), ("dg", f"k_dg{c}", 0.5), ("e", f"cubo_e{c}", np.log2(10) / 20)):
        k = D.loc[lunes, col].dropna().to_numpy()
        if len(k) < 3:
            continue
        usd = 2.0 ** (k * paso)
        dk = np.diff(k)
        filas.append({**nom, "defi": X, "semanas": len(k), "pct_semanas_con_cambio": 100 * (dk != 0).mean(),
                      "cv_umbral": usd.std() / usd.mean(), "salto_max_factor": 2.0 ** (np.abs(dk).max() * paso),
                      "umbral_min": usd.min(), "umbral_mediano": np.median(usd), "umbral_max": usd.max(),
                      "max_sobre_min": usd.max() / usd.min()})
    for X in ("c1", "c24"):
        u = D.loc[m & D["valido"], X].dropna().to_numpy()
        if len(u) < 30:
            continue
        sem = D.loc[lunes & D["valido"], X].dropna().to_numpy()
        ds = np.abs(np.diff(np.log2(sem))) if len(sem) > 2 else np.array([np.nan])
        filas.append({**nom, "defi": X + " (mediana diaria del umbral horario)", "semanas": len(sem),
                      "pct_semanas_con_cambio": 100 * (ds > 0.25).mean(), "cv_umbral": sem.std() / sem.mean() if len(sem) else np.nan,
                      "salto_max_factor": 2.0 ** np.nanmax(ds), "umbral_min": u.min(), "umbral_mediano": np.median(u),
                      "umbral_max": u.max(), "max_sobre_min": u.max() / u.min()})
    return filas


def horas_c(H, m_h, nom, X):
    h = H[m_h]
    u = h[X]
    med = u >= SUELO
    r = {**nom, "variante": X, "horas": len(h), "pct_ausente": 100 * u.isna().mean(),
         "pct_no_medible_lt50k": 100 * (u < SUELO).mean(), "pct_absurdo_lt10k": 100 * (u < 1e4).mean(),
         "pct_absurdo_gt10M": 100 * (u > 1e7).mean(), "pct_medible": 100 * med.mean()}
    if u.notna().sum():
        r.update(umbral_p5=u.quantile(0.05), umbral_p50=u.quantile(0.5), umbral_p95=u.quantile(0.95))
    med = med & (h["hist_nM"] > 0)     # los eventos M solo existen los dias con grupos
    if med.sum():
        r.update(pct_medibles_sin_evento=100 * (h.loc[med, "n_" + X] == 0).mean(), ev_dia_equiv=24 * h.loc[med, "n_" + X].mean())
    return r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--hasta", required=True)
    ap.add_argument("--salida", required=True)
    ap.add_argument("--reps", type=int, default=10000)
    a = ap.parse_args()
    hasta = dia(a.hasta)
    os.makedirs(a.salida, exist_ok=True)
    tramos = {k: v for k, v in TRAMOS.items() if v[0] <= hasta}
    frec, estab, reg, sm, hc, cord, bybit, crit = [], [], [], [], [], [], [], []
    datos = {}
    for s in SERIES:
        x = carga(s, hasta)
        datos[s] = x
        nom0 = {"bolsa": s[0], "mercado": s[1], "simbolo": s[2]}
        for c in TIPOS:
            D = x[c]
            nom = {**nom0, "tipo": TIPOS[c]}
            periodos = {f"{y}": D["ano"] == y for y in sorted(D["ano"].unique())}
            periodos.update({k: (D["d"] >= v[0]) & (D["d"] <= v[1]) for k, v in tramos.items()})
            for X in DEFS:
                for per, m in periodos.items():
                    if m.sum():
                        frec.append({**nom, "defi": X, "periodo": per, **fila_frec(D, X, m)})
            for per in tramos:
                estab += estab_umbral(D, c, periodos[per], {**nom, "periodo": per})
            # regimenes: terciles de volumen y de precio fijados con ajuste+seleccion
            mas = periodos["ajuste+seleccion"] & D["valido"]
            if c == "M" and mas.sum() > 90:
                for var in ("vol", "cierre"):
                    q1, q2 = D.loc[mas, var].quantile([1 / 3, 2 / 3])
                    ter = np.where(D[var] <= q1, "bajo", np.where(D[var] <= q2, "medio", "alto"))
                    for per in ("ajuste+seleccion", "sellado"):
                        if per not in tramos:
                            continue
                        for X in DEFS:
                            r = {**nom, "defi": X, "periodo": per, "regimen": var}
                            for tz in ("bajo", "medio", "alto"):
                                f = fila_frec(D, X, periodos[per] & (ter == tz))
                                r["ev_dia_" + tz], r["pct_vol_" + tz], r["n_" + tz] = f.get("ev_dia"), f.get("pct_vol"), f["n_efectivo"]
                            if r["ev_dia_bajo"] and r["ev_dia_alto"] is not None:
                                r["razon_ev_alto_bajo"] = r["ev_dia_alto"] / r["ev_dia_bajo"]
                                r["razon_pct_alto_bajo"] = r["pct_vol_alto"] / r["pct_vol_bajo"]
                            reg.append(r)
            # criterios del preregistro (seccion 5), por serie y definicion, tipo M y S
            for per in tramos:
                if per in ("ajuste", "seleccion"):
                    continue
                anos = [y for y in sorted(D["ano"].unique()) if (periodos[str(y)] & periodos[per]).sum() > 0]
                for X in DEFS:
                    f = fila_frec(D, X, periodos[per])
                    pa = [fila_frec(D, X, periodos[str(y)] & periodos[per]) for y in anos]
                    pa = [(q["pct_vol"], q["ev_dia"]) for q in pa if q["n_efectivo"] >= 60]
                    r = {**nom, "defi": X, "periodo": per, "n_efectivo": f["n_efectivo"], "pct_medible": f["pct_medible"],
                         "pct_dias_cero": f.get("pct_dias_cero"), "ev_dia": f.get("ev_dia"), "pct_vol": f.get("pct_vol"),
                         "cv_n": f.get("cv_n"), "cv_pct": f.get("cv_pct"), "anos": len(pa)}
                    if len(pa) >= 2 and min(q[0] for q in pa) > 0 and min(q[1] for q in pa) > 0:
                        r["razon_anual_pct_vol"] = max(q[0] for q in pa) / min(q[0] for q in pa)
                        r["razon_anual_ev_dia"] = max(q[1] for q in pa) / min(q[1] for q in pa)
                    crit.append(r)
        # S frente a M: dias validos en los dos tipos
        S, M = x["S"], x["M"]
        for per, (d0, d1) in tramos.items():
            m = (S["d"] >= d0) & (S["d"] <= d1)
            for X in ("a", "b", "d", "dg", "e"):
                v = (S["val_" + X] & M["val_" + X] & m).to_numpy()
                if v.sum() == 0:
                    continue
                sm.append({**nom0, "defi": X, "periodo": per, "n_efectivo": int(v.sum()),
                           "ev_dia_S": S.loc[v, "n_" + X].mean(), "ev_dia_M": M.loc[v, "n_" + X].mean(),
                           "razon_ev_M_S": M.loc[v, "n_" + X].sum() / max(1e-9, S.loc[v, "n_" + X].sum()),
                           "pct_vol_S": 100 * S.loc[v, "u_" + X].sum() / S.loc[v, "vol"].sum(),
                           "pct_vol_M": 100 * M.loc[v, "u_" + X].sum() / M.loc[v, "vol"].sum(),
                           "umbral_S": S.loc[v, "thr_" + X].median(), "umbral_M": M.loc[v, "thr_" + X].median()})
            # horas de c (tipo M para los eventos; el umbral no depende del tipo)
            H = x["H"]
            vd = set(S.loc[S["valido"] & m, "d"])
            mh = H["d"].isin(vd)
            for X in ("c1", "c24"):
                r = horas_c(H, mh, {**nom0, "periodo": per}, X)
                if X == "c1":
                    for Y in ("c1", "a"):
                        hh = H[mh]
                        r[f"concordancia_{Y}_su_hora"] = 100 * hh["cp_" + Y].sum() / max(1e-9, hh["cd_" + Y].sum())
                        r[f"concordancia_{Y}_hora_previa"] = 100 * hh["pp_" + Y].sum() / max(1e-9, hh["pd_" + Y].sum())
                hc.append(r)
            # cordura: histograma frente a velas, y `a` por histograma frente a `grandes`
            v = (S["valido"] & m).to_numpy()
            if v.sum():
                cord.append({**nom0, "periodo": per, "dias": int(v.sum()),
                             "hist_S_sobre_velas": S.loc[v, "hist_usdS"].sum() / S.loc[v, "vol"].sum(),
                             "hist_M_sobre_velas": S.loc[v, "hist_usdM"].sum() / S.loc[v, "vol"].sum(),
                             "n_a_hist_sobre_grandes_S": S.loc[v, "n_ah"].sum() / max(1, S.loc[v, "n_a"].sum()),
                             "n_a_hist_sobre_grandes_M": M.loc[v, "n_ah"].sum() / max(1, M.loc[v, "n_a"].sum())})
        if s[0] == "bybit" and s[1] == "perpetuo":
            for per, d0, d1 in (("antes 2021-06-07..12-06", "2021-06-07", "2021-12-06"),
                                ("durante 2021-12-07..2022-12-20", "2021-12-07", "2022-12-20"),
                                ("despues 2022-12-21..2023-06-20", "2022-12-21", "2023-06-20")):
                m = (S["d"] >= dia(d0)) & (S["d"] <= dia(d1)) & S["valido"]
                if m.sum() == 0:
                    continue
                r = {"simbolo": s[2], "periodo": per, "dias_validos": int(m.sum()),
                     "dias_con_grupos": int((M.loc[m, "hist_nM"] > 0).sum()),
                     "ops_dia_S_mill": S.loc[m, "hist_nS"].mean() / 1e6, "grupos_dia_M_mill": M.loc[m, "hist_nM"].mean() / 1e6}
                for X in ("a", "b", "e"):
                    r[f"ev_dia_{X}_S"] = S.loc[m, "n_" + X].mean()
                    r[f"pct_vol_{X}_S"] = 100 * S.loc[m, "u_" + X].sum() / S.loc[m, "vol"].sum()
                    r[f"ev_dia_{X}_M"] = M.loc[m, "n_" + X].mean()
                r["umbral_e_S"] = S.loc[m, "thr_e"].median()
                r["k_dM_distintos"] = M.loc[m, "k_dM"].nunique()
                bybit.append(r)
    T = {"frecuencia": frec, "estabilidad_umbral": estab, "regimenes": reg, "s_frente_m": sm, "horas_c": hc,
         "cordura": cord, "bybit_sin_grupos": bybit, "criterios": crit}
    T = {k: pd.DataFrame(v) for k, v in T.items()}
    # ejecuciones de lado nulo, por serie y mes (paso 1)
    nul = []
    for s in SERIES:
        e = pd.read_parquet(f"{P}/p1/{nombre(s)}_esc.parquet")
        e = e[(e["tipo"] == "ejecucion") & (e["d"] <= hasta)]
        e["mes"] = (EPOCA + pd.to_timedelta(e["d"], unit="D")).dt.strftime("%Y-%m")
        g = e.groupby("mes")[["n", "usd", "n_nulo", "usd_nulo"]].sum()
        g = g[g["n_nulo"] > 0]
        H = datos[s]["H"]
        H["mesh"] = (EPOCA + pd.to_timedelta(H["d"], unit="D")).dt.strftime("%Y-%m")
        for mes, r in g.iterrows():
            hm = H[H["mesh"] == mes]
            nul.append({"bolsa": s[0], "mercado": s[1], "simbolo": s[2], "mes": mes, "ejec_ge50k": int(r["n"]),
                        "ejec_ge50k_lado_nulo": int(r["n_nulo"]), "pct_usd_nulo": 100 * r["usd_nulo"] / r["usd"],
                        "horas_del_mes": len(hm), "horas_sin_delta": int(hm["delta"].isna().sum())})
    T["lado_nulo"] = pd.DataFrame(nul)
    for k, v in T.items():
        v.to_csv(f"{a.salida}/{k}.tsv", sep="\t", index=False, float_format="%.6g")

    # ------------------------------------------------------------ pruebas (seccion 4) y estimaciones con IC
    hip = []
    comp = [(X, cv) for cv in ("CVn", "CVp") for X in ("a", "b", "c1", "c24", "e", "dg")]
    for fam, per in (("F1", "ajuste+seleccion"), ("F2", "sellado")):
        if per not in tramos:
            continue
        d0, d1 = tramos[per]
        d1 = min(d1, hasta)
        eje = np.arange(d0, d1 + 1)
        meses = (EPOCA + pd.to_timedelta(eje, unit="D")).strftime("%Y-%m").to_numpy()
        ns = len(PRINCIPALES)
        capas = {}

        def capa(nom):
            return capas.setdefault(nom, np.full((len(eje), ns), np.nan))
        entran = {}
        for j, s in enumerate(PRINCIPALES):
            S = datos[s]["S"].set_index("d").reindex(eje)
            M = datos[s]["M"].set_index("d").reindex(eje)
            for X in ("a", "b", "c1", "c24", "e", "dg"):
                v = (M["val_" + X].fillna(False) & M["val_d"].fillna(False)).to_numpy(bool)
                entran[(X, j)] = int(v.sum())
                if v.sum() < 180:
                    continue
                for nomc, col in ((f"n_{X}", "n_" + X), (f"nd_{X}", "n_d"), (f"p_{X}", "pct_" + X), (f"pd_{X}", "pct_d")):
                    capa(nomc)[v, j] = M.loc[M.index[v], col].to_numpy()
            for X in ("a", "b", "d", "e"):
                v = (M["val_" + X].fillna(False) & S["val_" + X].fillna(False)).to_numpy(bool)
                if v.sum() < 180:
                    continue
                for nomc, tab, col in ((f"mn_{X}", M, "n_" + X), (f"sn_{X}", S, "n_" + X), (f"mu_{X}", M, "u_" + X), (f"su_{X}", S, "u_" + X)):
                    capa(nomc)[v, j] = tab.loc[tab.index[v], col].to_numpy()
            v = M["valido"].fillna(False).to_numpy(bool)
            if v.sum() >= 180:
                for Y in ("c1", "a"):
                    for p in ("cp_", "cd_", "pp_", "pd_"):
                        capa("k" + p + Y)[v, j] = M.loc[M.index[v], p + Y].to_numpy()
        for X in ("a", "b", "c1", "c24", "e", "dg"):
            for nomc in (f"n_{X}", f"nd_{X}", f"p_{X}", f"pd_{X}"):
                capa(nomc)
        for X in ("a", "b", "d", "e"):
            for nomc in (f"mn_{X}", f"sn_{X}", f"mu_{X}", f"su_{X}"):
                capa(nomc)
        noms = list(capas)
        A = np.stack([capas[k] for k in noms], axis=1)      # dias x capas x series
        pos = {k: i for i, k in enumerate(noms)}
        desc = [(f"razon_ev_M_S_{X}", f"mn_{X}", f"sn_{X}") for X in ("a", "b", "d", "e")] + \
               [(f"razon_usd_M_S_{X}", f"mu_{X}", f"su_{X}") for X in ("a", "b", "d", "e")] + \
               [(f"concordancia_{Y}_{q}", f"k{p}p_{Y}", f"k{p}d_{Y}") for Y in ("c1", "a")
                for q, p in (("su_hora", "c"), ("hora_previa", "p"))]

        def est(idx):
            B = A[idx]
            with np.errstate(all="ignore"):
                mu = np.nanmean(B, axis=0)
                cv = np.nanstd(B, axis=0) / mu
                su = np.nansum(B, axis=0)
                su[np.isnan(mu)] = np.nan
                out = []
                for X, c_ in comp:
                    a_, b_ = (f"n_{X}", f"nd_{X}") if c_ == "CVn" else (f"p_{X}", f"pd_{X}")
                    out.append(np.nanmedian(cv[pos[a_]] - cv[pos[b_]]))
                for _, num, den in desc:
                    out.append(np.nanmedian(su[pos[num]] / su[pos[den]]))
            return np.array(out)
        import warnings
        warnings.simplefilter("ignore")
        base, reps = bootstrap_bloques(meses, est, n=a.reps)
        lo, hi = ic95(reps)
        p = p_bilateral(reps[:, :len(comp)], 0.0)
        ph = holm(p)
        for i, (X, c_) in enumerate(comp):
            ne = [entran[(X, j)] for j in range(ns) if entran[(X, j)] >= 180]
            hip.append({"id": f"T41-{fam}-{i + 1:02d}", "modulo": "t41", "familia": fam,
                        "hipotesis": f"mediana entre series de {c_}({X}) - {c_}(d) = 0", "variante": f"{X} frente a d, tipo grupo_1ms",
                        "muestra": per, "n_efectivo": f"{len(ne)} series; {int(np.median(ne)) if ne else 0} dias (mediana); {len(set(meses))} meses",
                        "estadistico": f"dif. de {c_} (mediana de series)", "valor": base[i], "ic95_inf": lo[i], "ic95_sup": hi[i],
                        "p_bruta": p[i], "p_holm": ph[i],
                        "decision": ("rechaza: " + ("X mas estable que d" if base[i] < 0 else "d mas estable que X")) if ph[i] < 0.05 else "no rechaza",
                        "preregistrada": "si", "nota": "bootstrap pareado por meses, 10.000 replicas, semilla 32052" if a.reps == 10000 else f"reps={a.reps}"})
        for i, (nomd, num, den) in enumerate(desc):
            k = len(comp) + i
            nser = int(np.sum(~np.isnan(np.nanmean(capas[num], axis=0))))
            hip.append({"id": f"T41-{fam}-D{i + 1:02d}", "modulo": "t41", "familia": fam + "-descriptiva",
                        "hipotesis": "estimacion con IC, sin prueba", "variante": nomd, "muestra": per,
                        "n_efectivo": f"{nser} series; {len(set(meses))} meses", "estadistico": "mediana de series de la razon de sumas",
                        "valor": base[k], "ic95_inf": lo[k], "ic95_sup": hi[k], "p_bruta": "", "p_holm": "",
                        "decision": "descriptivo", "preregistrada": "si", "nota": "no entra en Holm"})
    Hh = pd.DataFrame(hip)
    Hh.to_csv(f"{a.salida}/HIPOTESIS.tsv", sep="\t", index=False, float_format="%.6g")

    # ------------------------------------------------------------ cifras de contraste y resumen corto
    x = datos[("binance", "perpetuo", "BTC")]
    hs = x["HS"]
    h0, h1 = dia("2024-01-01") * 24, dia("2025-01-01") * 24
    q = hs[(hs["h"] >= h0) & (hs["h"] < h1)]
    print(f"CONTRASTE binance perpetuo BTC 2024, ejecucion >= 1e6: eventos {q['n_a'].sum():.0f} / 366 dias = {q['n_a'].sum() / 366:.2f} por dia; "
          f"usd {q['u_a'].sum():.6g}; histograma usd total {q['u_tot'].sum():.6g} -> {100 * q['u_a'].sum() / q['u_tot'].sum():.4f} %; "
          f"velas {q['volumen_usd'].sum():.6g} -> {100 * q['u_a'].sum() / q['volumen_usd'].sum():.4f} %; horas con histograma {q['u_tot'].notna().sum()}")
    pd.set_option("display.width", 250)
    pd.set_option("display.max_columns", 30)
    C = T["criterios"]
    C = C[(C["tipo"] == "grupo_1ms") & ((C["bolsa"] == "binance") | (C["mercado"] == "perpetuo"))]
    for per in C["periodo"].unique():
        print("== criterios, mediana de las 12 series principales, tipo M,", per)
        print(C[C["periodo"] == per].groupby("defi")[["pct_medible", "pct_dias_cero", "ev_dia", "pct_vol", "cv_n", "cv_pct",
              "razon_anual_pct_vol", "razon_anual_ev_dia"]].median().round(2).to_string())
    if len(Hh):
        print(Hh[["id", "variante", "muestra", "valor", "ic95_inf", "ic95_sup", "p_bruta", "p_holm", "decision"]].round(4).to_string(index=False))


if __name__ == "__main__":
    main()
