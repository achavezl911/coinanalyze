"""Familias A (Bybit/OKX frente a Binance) y B (liderazgo de precio a 1/5/15 min). Preregistro: ../preregistro.md
uso: mide_ab.py --fase desarrollo|sellado
desarrollo: solo datos < 2025-07-01. sellado: solo datos >= 2025-07-01 (una corrida)."""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib_mt32 import (PRIV, PUB, SIMBOLOS, T0, T_CORTE, T_SELLADO, TRAMO_NOMBRE, Pruebas, anio_de_t, boot,
                      cierre_cubo, escribe_tsv, mes_de_t, sumas_por_bloque, tramo_de_t)

fase = sys.argv[sys.argv.index("--fase") + 1]
assert fase in ("desarrollo", "sellado")
N = (T_CORTE - T0) // 60
I_SELL = (T_SELLADO - T0) // 60
SEG = slice(0, I_SELL) if fase == "desarrollo" else slice(I_SELL, N)
T_INI = T0 if fase == "desarrollo" else T_SELLADO
TRAMOS = [1, 2, 12] if fase == "desarrollo" else [3]


def carga(bolsa, mercado, sim):
    z = np.load(f"{PRIV}/m1_{bolsa}_{mercado}_{sim}.npz")
    return {k: z[k][SEG] for k in ("c", "v", "n", "cob")}


n_min = SEG.stop - SEG.start
t_min = T_INI + 60 * np.arange(n_min, dtype=np.int64)
P = Pruebas()
desc_precio, desc_vol, desc_rv, desc_lid = [], [], [], []


def en_tramo(tr, tramo):
    return (tr == 1) | (tr == 2) if tramo == 12 else tr == tramo


# ------------------------------------------------------------------ A
def corr_de_sumas(T):
    n, a, b, aa, bb, ab = (T[..., j] for j in range(6))
    return (ab - a * b / n) / np.sqrt((aa - a * a / n) * (bb - b * b / n))


for sim in SIMBOLOS:
    for mercado in ("perpetuo", "spot"):
        bn = carga("binance", mercado, sim)
        otras = {b: carga(b, mercado, sim) for b in ("bybit", "okx")}
        # cuota de volumen: dias con cobertura completa en las tres
        dia = (t_min // 86400)
        dias, inv = np.unique(dia, return_inverse=True)
        completo = np.ones(len(dias), dtype=bool)
        vd = {}
        for b, s in [("binance", bn)] + list(otras.items()):
            completo &= np.bincount(inv, weights=s["cob"], minlength=len(dias)) == 1440
            vd[b] = np.bincount(inv, weights=np.nan_to_num(s["v"].astype(float)), minlength=len(dias))
        an_d = anio_de_t(dias * 86400)
        tr_d = tramo_de_t(dias * 86400)
        periodos = [(str(a), an_d == a) for a in np.unique(an_d)] + [(TRAMO_NOMBRE[k], en_tramo(tr_d, k)) for k in TRAMOS]
        for nombre, m in periodos:
            mm = m & completo
            if mm.sum() == 0:
                continue
            tot = sum(vd[b][mm].sum() for b in vd)
            desc_vol.append({"simbolo": sim, "mercado": mercado, "periodo": nombre, "fase": fase, "dias_comunes": int(mm.sum()),
                             **{f"cuota_{b}_pct": 100 * vd[b][mm].sum() / tot for b in vd},
                             "usd_dia_binance_M": vd["binance"][mm].mean() / 1e6})
        an_m = anio_de_t(t_min)
        tr_m = tramo_de_t(t_min)
        for b, s in otras.items():
            # diferencia de precio de cierre de 1 min
            ok = np.isfinite(bn["c"]) & np.isfinite(s["c"])
            d = np.full(n_min, np.nan)
            d[ok] = 1e4 * np.log(s["c"][ok] / bn["c"][ok])
            periodos = [(str(a), an_m == a) for a in np.unique(an_m)] + [(TRAMO_NOMBRE[k], en_tramo(tr_m, k)) for k in TRAMOS]
            for nombre, m in periodos:
                x = d[m & ok]
                if len(x) < 1000:
                    continue
                ax = np.abs(x)
                q = np.percentile(ax, [50, 95, 99])
                desc_precio.append({"simbolo": sim, "mercado": mercado, "bolsa": b, "periodo": nombre, "fase": fase,
                                    "n_min": len(x), "pct_min_con_ambos": 100 * len(x) / max(1, int((m & (s["cob"] == 1)).sum())),
                                    "media_pb": x.mean(), "media_abs_pb": ax.mean(), "p50_abs_pb": q[0],
                                    "p95_abs_pb": q[1], "p99_abs_pb": q[2]})
            # RV diaria de 5 min con retornos comunes
            ca, cb = cierre_cubo(bn["c"], 5), cierre_cubo(s["c"], 5)
            ra = np.diff(np.log(ca))
            rb = np.diff(np.log(cb))
            okr = np.isfinite(ra) & np.isfinite(rb)
            t5 = T_INI + 300 * np.arange(1, len(ca), dtype=np.int64)
            d5 = t5 // 86400
            dd, inv5 = np.unique(d5, return_inverse=True)
            nr = np.bincount(inv5, weights=okr, minlength=len(dd))
            rva = np.bincount(inv5, weights=np.where(okr, ra * ra, 0), minlength=len(dd))
            rvb = np.bincount(inv5, weights=np.where(okr, rb * rb, 0), minlength=len(dd))
            vale = (nr >= 250) & (rva > 0) & (rvb > 0)
            la, lb = np.log(rva[vale]), np.log(rvb[vale])
            L = lb - la
            td = dd[vale] * 86400
            an_v, tr_v, mes_v = anio_de_t(td), tramo_de_t(td), mes_de_t(td)
            periodos = [(str(a), an_v == a, False) for a in np.unique(an_v)] + [(TRAMO_NOMBRE[k], en_tramo(tr_v, k), True) for k in TRAMOS]
            for nombre, m, con_boot in periodos:
                if m.sum() < 20:
                    continue
                aL = np.abs(L[m])
                fila = {"simbolo": sim, "mercado": mercado, "bolsa": b, "periodo": nombre, "fase": fase, "n_dias": int(m.sum()),
                        "media_L": L[m].mean(), "p50_abs_L": np.median(aL), "p95_abs_L": np.percentile(aL, 95),
                        "corr_lnRV": np.corrcoef(la[m], lb[m])[0, 1], "factor_sigma": float(np.exp(L[m].mean() / 2))}
                if con_boot:
                    cols = np.column_stack([np.ones(m.sum()), la[m], lb[m], la[m] ** 2, lb[m] ** 2, la[m] * lb[m]])
                    _, S = sumas_por_bloque(mes_v[m], cols)
                    r = boot(S, lambda T: np.stack([(T[..., 2] - T[..., 1]) / T[..., 0], corr_de_sumas(T)], axis=-1))
                    fila.update({"media_L_inf": r["inf"][0], "media_L_sup": r["sup"][0], "corr_inf": r["inf"][1], "corr_sup": r["sup"][1]})
                    equiv = (r["inf"][0] >= -0.05) and (r["sup"][0] <= 0.05) and (r["valor"][1] >= 0.99)
                    fila["equivalente"] = "SI" if equiv else "NO"
                    if nombre in ("DESARROLLO", "SELLADO"):
                        P.pon(f"A-{sim}-{mercado}-{b}", "A", "RV diaria 5 min de la bolsa equivale a la de Binance (IC de media L en +-0,05 y corr>=0,99)",
                              f"{sim} {mercado} {b}", nombre, m.sum(), r["B"], "media de L=ln(RV_X/RV_Binance)", r, 0,
                              nota=f"corr_lnRV={r['valor'][1]:.4f} [{r['inf'][1]:.4f};{r['sup'][1]:.4f}] equivalente={fila['equivalente']}")
                desc_rv.append(fila)
    print("A hecho", sim, flush=True)

# ------------------------------------------------------------------ B
PARES = [("perp Binance-Bybit", ("binance", "perpetuo"), ("bybit", "perpetuo")),
         ("perp Binance-OKX", ("binance", "perpetuo"), ("okx", "perpetuo")),
         ("spot Binance-Bybit", ("binance", "spot"), ("bybit", "spot")),
         ("spot Binance-OKX", ("binance", "spot"), ("okx", "spot")),
         ("Binance perp-spot", ("binance", "perpetuo"), ("binance", "spot"))]
T_BYB_INI, T_BYB_FIN = 1638835200, 1671580800  # 2021-12-07 .. 2022-12-21 (segundos enteros en Bybit perpetuo)


def f_lid(T):
    n, x, xx = T[..., 0], T[..., 1], T[..., 2]
    cs = []
    for k in range(3):
        y, yy, xy = T[..., 3 + 3 * k], T[..., 4 + 3 * k], T[..., 5 + 3 * k]
        cs.append((xy - x * y / n) / np.sqrt((xx - x * x / n) * (yy - y * y / n)))
    return np.stack([cs[0] - cs[2], cs[0], cs[1], cs[2]], axis=-1)


def liderazgo(x, y, valido, t, sim, par, s, variante, en_holm):
    """x(t), y(t): retornos en la rejilla de cubos; valido: mascara adicional por cubo."""
    ok = np.zeros(len(x), dtype=bool)
    ok[1:-1] = np.isfinite(x[1:-1]) & np.isfinite(y[:-2]) & np.isfinite(y[1:-1]) & np.isfinite(y[2:])
    if valido is not None:
        ok &= valido
    idx = np.flatnonzero(ok)
    if len(idx) < 5000:
        return
    xv = x[idx]
    cols = [np.ones(len(idx)), xv, xv * xv]
    for k in (-1, 0, 1):
        yv = y[idx + k]
        cols += [yv, yv * yv, xv * yv]
    cols = np.column_stack(cols)
    tt = t[idx]
    dia, tr = tt // 86400, tramo_de_t(tt)
    sub = [(TRAMO_NOMBRE[k], en_tramo(tr, k)) for k in TRAMOS]
    if par == "perp Binance-Bybit" and s == 1 and variante == "todos" and fase == "desarrollo":
        seg = (tt >= T_BYB_INI) & (tt < T_BYB_FIN)
        sub += [("ajuste: Bybit en segundos enteros (2021-12-07..2022-12-20)", seg), ("ajuste: resto", (tr == 1) & ~seg)]
    for nombre, m in sub:
        if m.sum() < 5000:
            continue
        _, S = sumas_por_bloque(dia[m], cols[m])
        r = boot(S, f_lid)
        pico0 = bool(r["valor"][2] >= max(r["valor"][1], r["valor"][3]))
        desc_lid.append({"simbolo": sim, "par": par, "escala_min": s, "variante": variante, "muestra": nombre, "fase": fase,
                         "n_cubos": int(m.sum()), "dias": r["B"], "c_menos1": r["valor"][1], "c_0": r["valor"][2], "c_mas1": r["valor"][3],
                         "c_menos1_inf": r["inf"][1], "c_menos1_sup": r["sup"][1], "c_mas1_inf": r["inf"][3], "c_mas1_sup": r["sup"][3],
                         "asim": r["valor"][0], "asim_inf": r["inf"][0], "asim_sup": r["sup"][0], "p": r["p"][0], "pico_en_0": "SI" if pico0 else "NO"})
        if nombre in ("DESARROLLO", "SELLADO"):
            P.pon(f"B-{sim}-{par.replace(' ', '_')}-{s}m-{variante}", "B" if en_holm else "B-sec",
                  "ASIM = corr(x_t,y_t-1) - corr(x_t,y_t+1) = 0 (x = primero del par, y = segundo)",
                  f"{sim} {par} {s} min {variante}", nombre, m.sum(), r["B"], "ASIM", r, 0, en_holm="SI" if en_holm else "NO",
                  nota=f"c(-1)={r['valor'][1]:.4f} c(0)={r['valor'][2]:.4f} c(+1)={r['valor'][3]:.4f} pico_en_0={'SI' if pico0 else 'NO'}")


for sim in SIMBOLOS:
    for par, a, b in PARES:
        sa, sb = carga(a[0], a[1], sim), carga(b[0], b[1], sim)
        for s in (1, 5, 15):
            ca, cb = cierre_cubo(sa["c"], s), cierre_cubo(sb["c"], s)
            x = np.concatenate([[np.nan], np.diff(np.log(ca))])
            y = np.concatenate([[np.nan], np.diff(np.log(cb))])
            t = T_INI + 60 * s * np.arange(len(ca), dtype=np.int64)
            liderazgo(x, y, None, t, sim, par, s, "todos", True)
            if s == 1:
                act = (sa["n"] >= 10) & (sb["n"] >= 10)
                v = np.zeros(len(act), dtype=bool)
                v[1:-1] = act[:-2] & act[1:-1] & act[2:]
                liderazgo(x, y, v, t, sim, par, s, "activos", False)
        print("B hecho", sim, par, flush=True)

sal = f"{PUB}/tablas"
escribe_tsv(f"{sal}/A_precio_{fase}.tsv", desc_precio)
escribe_tsv(f"{sal}/A_volumen_{fase}.tsv", desc_vol)
escribe_tsv(f"{sal}/A_rv_{fase}.tsv", desc_rv)
escribe_tsv(f"{sal}/B_liderazgo_{fase}.tsv", desc_lid)
P.escribe(f"{sal}/pruebas_AB_{fase}.tsv")
print("pruebas", len(P.filas))
# resumen corto
for f in desc_rv:
    if f["periodo"] in ("DESARROLLO", "SELLADO"):
        print("RV", f["simbolo"], f["mercado"], f["bolsa"], f["n_dias"], round(f["media_L"], 4), round(f["media_L_inf"], 4), round(f["media_L_sup"], 4),
              "corr", round(f["corr_lnRV"], 4), f["equivalente"])
for f in desc_precio:
    if f["periodo"] in ("DESARROLLO", "SELLADO"):
        print("PRECIO", f["simbolo"], f["mercado"], f["bolsa"], f["n_min"], *(round(f[k], 2) for k in ("media_pb", "media_abs_pb", "p50_abs_pb", "p95_abs_pb", "p99_abs_pb")))
for f in desc_vol:
    if f["periodo"] in ("DESARROLLO", "SELLADO"):
        print("VOL", f["simbolo"], f["mercado"], f["dias_comunes"], *(round(f[k], 1) for k in ("cuota_binance_pct", "cuota_bybit_pct", "cuota_okx_pct")))
for f in desc_lid:
    if f["muestra"] not in ("ajuste",):
        print("LID", f["simbolo"], f["par"], f["escala_min"], f["variante"], f["muestra"][:22], f["n_cubos"], *(round(f[k], 4) for k in ("c_menos1", "c_0", "c_mas1", "asim", "asim_inf", "asim_sup")), f["pico_en_0"])
