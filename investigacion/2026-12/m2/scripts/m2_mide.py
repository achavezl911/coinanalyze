"""M2 · medidas agregadas sobre la base por evento de m2_base.py.

Uso: m2_mide.py seleccion   -> replica de #34b, QLIKE, calibracion por tercil, ELECCION (congelada en
                               tablas/eleccion.json), tasas, Brier, horas y costes en ajuste+seleccion.
     m2_mide.py sellado     -> abre el sellado UNA vez con la eleccion congelada (deja un cerrojo).
De lib_medidas solo se importa la fontaneria estadistica (semilla, IC, p, Holm, mes y tramo).
"""
import datetime as dt
import json
import math
import os
import sys

import numpy as np

sys.path.insert(0, "/home/impl/wt-fable-investigacion/investigacion/2026-12/scripts")
from lib_medidas import N_BOOT, SEMILLA, bootstrap_bloques, holm, ic95, mes_de_dia, p_bilateral, tramo_de_dia  # noqa: E402

M2 = "/home/impl/wt-fable-investigacion/investigacion/2026-12/m2"
PRIV = "/datos/investigacion/fable-1216/m2"
TAB = f"{M2}/tablas"
DIA = 86400
SELLADO_INI = 20270 * DIA
TR_SELLADO = 3          # el ensayo (prueba del codigo sin abrir el sellado) lo cambia a 2
SUF = "_sellado"
SIMS = ("BTCUSDT", "ETHUSDT", "SOLUSDT")
HOR = {"8h": 28800, "1d": 86400, "3d": 259200, "9d": 777600}
OFFS = (0, 4, 8, 12, 16, 20)
VAR = ("A", "AJ", "D", "DH", "I", "E")
DUPL = {("1d", "D"), ("8h", "I"), ("1d", "I")}     # identicas a otra variante a las 00:00Z: no se prueban dos veces
ESQ = {"L11": (1, 1, 1), "C11": (1, 1, -1), "L21": (2, 1, 1), "C21": (2, 1, -1)}
NAN = float("nan")
DET = {}
HIP = []


def p_paseo(arriba, abajo, terminos=60):
    largo, x = arriba + abajo, abajo
    tot = x / largo
    for n in range(1, terminos + 1):
        tot += 2 * (-1) ** n / (n * math.pi) * math.sin(n * math.pi * x / largo) * math.exp(-(n * math.pi) ** 2 / (2 * largo**2))
    return tot


P_RW = {"TP_L11": p_paseo(1, 1), "TP_C11": p_paseo(1, 1), "TP_L21": p_paseo(2, 1), "TP_C21": p_paseo(2, 1),
        "toca11": 2 * p_paseo(1, 1), "toca21": p_paseo(2, 1) + p_paseo(1, 2)}

# ---------------------------------------------------------------- remuestreo por sumas de bloque
_C = {}


def cuentas(B):
    """Veces que sale cada bloque en cada replica; MISMOS sorteos que lib_medidas.bootstrap_bloques."""
    if B not in _C:
        rng = np.random.default_rng(SEMILLA)
        C = np.zeros((N_BOOT, B))
        for r in range(N_BOOT):
            C[r] = np.bincount(rng.integers(0, B, B), minlength=B)
        _C[B] = C
    return _C[B]


def boot(meses, cols):
    cols = np.asarray(cols, dtype=float)
    if cols.ndim == 1:
        cols = cols[:, None]
    u, inv = np.unique(meses, return_inverse=True)
    S = np.zeros((len(u), cols.shape[1]))
    np.add.at(S, inv, cols)
    return S.sum(axis=0), cuentas(len(u)) @ S


def div(a, b):
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(b > 0, a / np.where(b > 0, b, 1), np.nan)


def resume(base, reps):
    """(valor, ic_inf, ic_sup, p bilateral contra 0) de un estadistico escalar y sus replicas."""
    base = float(base)
    if not np.isfinite(base) or np.isfinite(reps).sum() < 0.5 * len(reps):   # replicas con un tercil vacio: se descartan (como lib)
        return base, NAN, NAN, NAN
    lo, hi = ic95(reps)
    return base, float(lo), float(hi), float(p_bilateral(reps))


def anota(fam, hip, var, muestra, n, est, r, nota="", prereg="SI"):
    HIP.append({"familia": fam, "hipotesis": hip, "variante": var, "muestra": muestra, "n_efectivo": int(n),
                "estadistico": est, "valor": r[0], "ic95_inf": r[1], "ic95_sup": r[2], "p_bruta": r[3],
                "preregistrada": prereg, "nota": nota})


def cierra_hipotesis(fase, ruta=None):
    fams = {}
    for i, h in enumerate(HIP):
        if np.isfinite(h["p_bruta"]):
            fams.setdefault(h["familia"], []).append(i)
    for idx in fams.values():
        aj = holm([HIP[i]["p_bruta"] for i in idx])
        for i, p in zip(idx, aj):
            HIP[i]["p_holm"] = float(p)
    ruta = ruta or f"{M2}/HIPOTESIS.tsv"
    cab = ["id", "modulo", "familia", "hipotesis", "variante", "muestra", "n_efectivo", "estadistico", "valor", "ic95_inf",
           "ic95_sup", "p_bruta", "p_holm", "decision", "preregistrada", "nota"]
    previas = []
    if fase == "sellado" and os.path.exists(ruta):
        with open(ruta) as f:
            previas = [x for x in f.read().splitlines()[1:] if x]
    with open(ruta, "w") as f:
        f.write("\t".join(cab) + "\n")
        for x in previas:
            f.write(x + "\n")
        for k, h in enumerate(HIP, start=len(previas) + 1):
            ph = h.get("p_holm", NAN)
            if h.get("decision"):
                dec = h["decision"]
            elif not np.isfinite(h["p_bruta"]):
                dec = "sin prueba (descriptivo o sin muestra)"
            elif ph < 0.05:
                dec = "rechaza H0 (" + ("+" if h["valor"] > 0 else "-") + ")"
            else:
                dec = "no se rechaza H0"
            fila = [f"M2-{k:04d}", "m2", h["familia"], h["hipotesis"], h["variante"], h["muestra"], str(h["n_efectivo"]),
                    h["estadistico"]] + [("" if not np.isfinite(v) else f"{v:.5g}") for v in
                                         (h["valor"], h["ic95_inf"], h["ic95_sup"], h["p_bruta"], ph)] + [dec, h["preregistrada"], h["nota"]]
            f.write("\t".join(fila) + "\n")
    return len(previas), len(HIP), {k: len(v) for k, v in fams.items()}


def escribe(nombre, cab, filas):
    os.makedirs(TAB, exist_ok=True)
    with open(f"{TAB}/{nombre}", "w") as f:
        f.write("\t".join(cab) + "\n")
        for fila in filas:
            f.write("\t".join(x if isinstance(x, str) else ("" if (isinstance(x, float) and not np.isfinite(x)) else
                                                           (f"{x:.4g}" if isinstance(x, float) else str(x))) for x in fila) + "\n")


# ---------------------------------------------------------------- ventanas
_W = {}


def rejilla(sim, hn, hora):
    """Ventanas SIN solape de horizonte hn con entradas en t0 + hora + k*h (t0 = primer dia con prevision A)."""
    clave = (sim, hn, hora)
    if clave in _W:
        return _W[clave]
    d, h = DET[sim], HOR[hn]
    a0, s0 = d["0_1d_a"], d["0_1d_sig2"][0]
    t0 = int(a0[np.isfinite(s0)][0])
    ent = np.arange(t0 + hora * 3600, int(a0[-1]) + DIA, h, dtype=np.int64)
    n = len(ent)
    W = {"a": ent, "ok": np.zeros(n, dtype=bool), "sig2": np.full((len(VAR), n), np.nan),
         "terc": np.full((len(VAR), n), -1, dtype=np.int8), "idx": np.full((len(VAR), n, 4), -1, dtype=np.int32),
         "rv": np.full(n, np.nan), "mfe": np.full(n, np.nan), "mae": np.full(n, np.nan), "retfin": np.full(n, np.nan)}
    for off in OFFS:
        sel = np.flatnonzero((ent % DIA) // 3600 == off)
        if not len(sel):
            continue
        pre = f"{off}_{hn}_"
        ao = d[pre + "a"]
        pos = np.searchsorted(ao, ent[sel])
        esta = (pos < len(ao)) & (ao[np.minimum(pos, len(ao) - 1)] == ent[sel])
        sel, pos = sel[esta], pos[esta]
        W["ok"][sel] = d[pre + "valido"][pos]
        W["sig2"][:, sel] = d[pre + "sig2"][:, pos]
        W["terc"][:, sel] = d[pre + "terc"][:, pos]
        W["idx"][:, sel, :] = d[pre + "idx"][:, pos, :]
        for c in ("rv", "mfe", "mae", "retfin"):
            W[c][sel] = d[pre + c][pos]
    W["mes"] = mes_de_dia(ent // DIA)
    W["tr_ent"] = tramo_de_dia(ent // DIA)
    tr_fin = tramo_de_dia((ent + h - 1) // DIA)
    W["tr"] = np.where(W["tr_ent"] == tr_fin, W["tr_ent"], 0)
    W["AS"] = np.isin(W["tr_ent"], (1, 2)) & (ent + h <= SELLADO_INI)
    W["hora"] = (ent % DIA) // 3600
    _W[clave] = W
    return W


def en_muestra(W, muestra):
    if muestra == "AS":
        return W["AS"]
    return W["tr"] == {"ajuste": 1, "seleccion": 2, "SELLADO": TR_SELLADO}[muestra]


def sucesos(W, v, hn, paso=1):
    """Resultado de los 4 esquemas (TP, SL, ambigua; ambigua cuenta como SL) y toque de alguna barrera."""
    n = HOR[hn] // 60
    up1, dn1, up2, dn2 = (W["idx"][v][:, k] for k in range(4))

    def res(tp, sl):
        ttp, tsl = tp < n, sl < n
        btp, bsl = tp // paso, sl // paso
        return ttp & (~tsl | (btp < bsl)), tsl & (~ttp | (bsl <= btp)), ttp & tsl & (btp == bsl)

    return {"L11": res(up1, dn1), "C11": res(dn1, up1), "L21": res(up2, dn1), "C21": res(dn2, up1),
            "toca11": (up1 < n) | (dn1 < n), "toca21": (up2 < n) | (dn1 < n)}


def cols_tercil(toca, terc, m):
    return np.stack([toca & (terc == 0) & m, (terc == 0) & m, toca & (terc == 2) & m, (terc == 2) & m], axis=1).astype(float)


def dif_tercil(S):
    """100 * (P(toca | tercil bajo) - P(toca | tercil alto)) a partir de las 4 sumas."""
    return 100 * (div(S[..., 0], S[..., 1]) - div(S[..., 2], S[..., 3]))


# ---------------------------------------------------------------- secciones
def comprueba_remuestreo():
    W = rejilla("BTCUSDT", "1d", 0)
    m = W["ok"] & (W["idx"][0][:, 0] >= 0) & W["AS"]
    x = sucesos(W, 0, "1d")["toca11"][m].astype(float)
    mes = W["mes"][m]
    _b, reps = bootstrap_bloques(mes, lambda i: x[i].mean(), n=300)
    _s, R = boot(mes, np.stack([x, np.ones(len(x))], axis=1))
    mio = R[:300, 0] / R[:300, 1]
    print(f"remuestreo propio contra lib_medidas (300 replicas): max|dif| {np.max(np.abs(mio - reps[:, 0])):.1e}")


def replica():
    filas, lineas = [], []
    for sim in SIMS:
        for hn in HOR:
            W = rejilla(sim, hn, 0)
            base = W["ok"] & (W["idx"][0][:, 0] >= 0)
            s5, s1 = sucesos(W, 0, hn, paso=5), sucesos(W, 0, hn)
            sg = np.sqrt(W["sig2"][0])
            for tr, nom in ((1, "ajuste"), (2, "seleccion"), (3, "SELLADO")):
                m = base & (W["tr_ent"] == tr)
                n = int(m.sum())
                if n < 6:
                    continue
                fila = [sim, hn, nom, n]
                for e in ESQ:
                    tp, sl, amb = s5[e]
                    S, R = boot(W["mes"][m], np.stack([tp[m], sl[m], np.ones(n)], axis=1))
                    r = resume(100 * S[0] / S[2], 100 * R[:, 0] / R[:, 2])
                    fila += [r[0], r[1], r[2], 100 * S[1] / S[2], int(amb[m].sum()), int(s1[e][2][m].sum()),
                             100 * float(s1[e][0][m].mean()), 100 * float(s1[e][1][m].mean())]
                orden = np.sort(sg[m])
                c1, c2 = orden[n // 3], orden[2 * n // 3]
                terc = np.where(sg < c1, 0, np.where(sg >= c2, 2, 1))
                S, R = boot(W["mes"][m], cols_tercil(s5["toca11"], terc, m)[m])
                r = resume(dif_tercil(S), dif_tercil(R))
                S1 = cols_tercil(s1["toca11"], terc, m)[m].sum(axis=0)
                anota("M2-REPLICA", "replica #34b: P(tocar 1 sigma) tercil bajo - alto = 0 (cortes del tramo, 5 min)", "A",
                      f"{sim} {hn} {nom}", n, "dif. de toque en puntos", r,
                      nota="replica; el sellado estaba gastado: no decide" if tr == 3 else "replica")
                mf, ma = np.sort(W["mfe"][m] / sg[m]), np.sort(W["mae"][m] / sg[m])
                q = lambda v, p: float(v[int(p * (len(v) - 1))])  # noqa: E731
                fila += [100 * S[0] / S[1], 100 * S[2] / S[3], r[0], r[1], r[2], r[3], float(dif_tercil(S1)),
                         100 * float(s5["toca11"][m].mean()), 100 * float(s1["toca11"][m].mean()),
                         q(mf, .5), q(mf, .9), q(ma, .5), q(ma, .1)]
                filas.append(fila)
                if sim == "BTCUSDT":
                    lineas.append(f" {hn} {nom[:3]} n={n} L11 TP {fila[4]:.0f} [{fila[5]:.0f},{fila[6]:.0f}] SL {fila[7]:.0f} | C11 TP {fila[12]:.0f} SL {fila[15]:.0f} | "
                                  f"L21 TP {fila[20]:.0f} SL {fila[23]:.0f} | terciles {r[0]:+.0f} [{r[1]:+.0f},{r[2]:+.0f}] | amb 5min/1min L11 {fila[8]}/{fila[9]} L21 {fila[24]}/{fila[25]}")
    cab = ["simbolo", "horizonte", "tramo_por_entrada", "n"]
    for e in ESQ:
        cab += [f"{e}_TP5", f"{e}_TP5_inf", f"{e}_TP5_sup", f"{e}_SL5", f"{e}_amb5", f"{e}_amb1", f"{e}_TP1", f"{e}_SL1"]
    cab += ["toca_bajo5", "toca_alto5", "dif5", "dif5_inf", "dif5_sup", "p", "dif1", "toca5", "toca1", "mfe_p50", "mfe_p90", "mae_p50", "mae_p10"]
    escribe("replica_34b.tsv", cab, filas)
    print("REPLICA #34b (A, 5 min, empate = SL, cortes del tramo), BTC:")
    print("\n".join(lineas))


def qlike_seccion(muestras, fam, variantes_prueba, prereg_extra=None):
    """QLIKE de cada variante de varianza contra la RV posterior, anclas diarias a las 00:00Z."""
    filas, sesgo, medias = [], [], {}
    for sim in SIMS:
        d = DET[sim]
        for hn, h in HOR.items():
            pre = f"0_{hn}_"
            a, rv, sig2, terc = d[pre + "a"], d[pre + "rv"], d[pre + "sig2"][:5], d[pre + "terc"][:5]
            tr_e = tramo_de_dia(a // DIA)
            tr = np.where(tr_e == tramo_de_dia((a + h - 1) // DIA), tr_e, 0)
            comun = np.isfinite(rv) & np.isfinite(sig2).all(axis=0) & (terc >= 0).all(axis=0)
            with np.errstate(invalid="ignore", divide="ignore"):
                x = rv[None, :] / sig2
                ql = x - np.log(x) - 1
            mes = mes_de_dia(a // DIA)
            hd = max(1.0, h / DIA)
            for mu in muestras:
                m = comun & ((np.isin(tr_e, (1, 2)) & (a + h <= SELLADO_INI)) if mu == "AS" else (tr == {"ajuste": 1, "seleccion": 2, "SELLADO": TR_SELLADO}[mu]))
                n = int(m.sum())
                if n < 30:
                    continue
                S, R = boot(mes[m], np.concatenate([ql[:, m].T, np.ones((n, 1))], axis=1))
                for v in range(5):
                    medias[(mu, sim, hn, VAR[v])] = S[v] / n
                    r = (NAN, NAN, NAN, NAN)
                    if v > 0:
                        r = resume((S[v] - S[0]) / n, (R[:, v] - R[:, 0]) / R[:, 5])
                        if (hn, VAR[v]) in variantes_prueba and mu in variantes_prueba[(hn, VAR[v])]:
                            anota(fam, "QLIKE(variante) - QLIKE(A) = 0 contra la RV posterior", VAR[v], f"{sim} {hn} {mu}",
                                  n / hd, "dif. de QLIKE medio", r, nota=f"N bruto {n} anclas diarias (solapadas si h > 1 d)",
                                  prereg=(prereg_extra or {}).get(hn, "SI"))
                    filas.append([sim, hn, VAR[v], mu, n, int(n / hd), S[v] / n, r[0], r[1], r[2], r[3]])
                    for k in range(3):
                        g = m & (terc[v] == k)
                        if g.sum():
                            sesgo.append([sim, hn, VAR[v], mu, k, int(g.sum()), float(rv[g].mean() / sig2[v][g].mean()),
                                          float(np.mean(np.log(rv[g] / sig2[v][g])))])
    return filas, sesgo, medias


def cal_seccion(muestra, variantes, fam, horizontes, prereg_h=None, sufijo=""):
    """Diferencia de P(tocar 1 sigma) tercil bajo - alto (cortes del pasado, 1 min, ventanas sin solape desde 00Z)."""
    filas, difs = [], {}
    for sim in SIMS:
        for hn in horizontes:
            W = rejilla(sim, hn, 0)
            m = W["ok"] & en_muestra(W, muestra)
            for v in variantes:
                m = m & (W["idx"][v][:, 0] >= 0) & (W["terc"][v] >= 0)
            n = int(m.sum())
            for v in variantes:
                toca = sucesos(W, v, hn)["toca11"]
                S, R = boot(W["mes"][m], cols_tercil(toca, W["terc"][v], m)[m])
                r = resume(dif_tercil(S), dif_tercil(R)) if n >= 12 else (NAN, NAN, NAN, NAN)
                difs[(sim, hn, VAR[v])] = r[0]
                filas.append([sim, hn, VAR[v], muestra, n, int(S[1]), int(S[3]), 100 * float(toca[m].mean()) if n else NAN,
                              100 * float(div(S[0], S[1])), 100 * float(div(S[2], S[3])), r[0], r[1], r[2], r[3]])
                if (hn, VAR[v]) not in DUPL:
                    anota(fam, "P(tocar 1 sigma) tercil bajo - tercil alto = 0 (cortes del pasado, 1 min)", VAR[v],
                          f"{sim} {hn} {muestra}", n, "dif. de toque en puntos", r, prereg=(prereg_h or {}).get(hn, "SI"))
    escribe(f"cal{sufijo}.tsv", ["simbolo", "horizonte", "variante", "muestra", "n", "n_bajo", "n_alto", "toca", "toca_bajo",
                                "toca_alto", "dif", "dif_inf", "dif_sup", "p"], filas)
    return difs


def tasas_seccion(muestras, sigmas, fam, sufijo=""):
    filas, amb_priv = [], []
    for sim in SIMS:
        for hn in HOR:
            W = rejilla(sim, hn, 0)
            for v in sigmas:
                s1, s5 = sucesos(W, v, hn), sucesos(W, v, hn, paso=5)
                for mu in muestras:
                    m = W["ok"] & (W["idx"][v][:, 0] >= 0) & en_muestra(W, mu)
                    n = int(m.sum())
                    if n < 6:
                        continue
                    uno = np.ones(n)
                    for e in ESQ:
                        tp, sl, amb = s1[e]
                        S, R = boot(W["mes"][m], np.stack([tp[m], sl[m], uno], axis=1))
                        rt = resume(100 * S[0] / S[2], 100 * R[:, 0] / R[:, 2])
                        rs = resume(100 * S[1] / S[2], 100 * R[:, 1] / R[:, 2])
                        filas.append([sim, hn, VAR[v], mu, e, n, rt[0], rt[1], rt[2], rs[0], rs[1], rs[2],
                                      100 - rt[0] - rs[0], int(amb[m].sum()), int(s5[e][2][m].sum()),
                                      100 * float((tp[m] | amb[m]).mean())])
                        for k in np.flatnonzero(amb & m):
                            amb_priv.append(f"{sim}\t{hn}\t{VAR[v]}\t{mu}\t{e}\t{int(W['a'][k])}\t{int(W['idx'][v][k, 0])}\t{int(W['idx'][v][k, 1])}")
                    if mu in ("AS", "SELLADO"):
                        for par, (el, ec) in (("1:1", ("L11", "C11")), ("2:1", ("L21", "C21"))):
                            S, R = boot(W["mes"][m], np.stack([s1[el][0][m], s1[ec][0][m], uno], axis=1))
                            r = resume(100 * (S[0] - S[1]) / S[2], 100 * (R[:, 0] - R[:, 1]) / R[:, 2])
                            anota(f"{fam}-{VAR[v]}", f"P(TP largo) - P(TP corto) = 0, barreras {par}", VAR[v], f"{sim} {hn} {mu}", n,
                                  "dif. en puntos", r)
    escribe(f"tasas{sufijo}.tsv", ["simbolo", "horizonte", "sigma", "muestra", "esquema", "n", "TP", "TP_inf", "TP_sup", "SL",
                                  "SL_inf", "SL_sup", "vence", "amb_1min", "amb_5min", "TP_si_ambigua_TP"], filas)
    with open(f"{PRIV}/ambiguas_1min{sufijo}.tsv", "w") as f:
        f.write("simbolo\thorizonte\tsigma\tmuestra\tesquema\tentrada\tmin_arriba\tmin_abajo\n" + "\n".join(amb_priv) + "\n")
    return len(amb_priv)


def brier_seccion(eval_tramo, sigmas, fam, sufijo="", prereg=None):
    filas = []
    nom = {1: "ajuste", 2: "seleccion", 3: "SELLADO"}[eval_tramo]
    for sim in SIMS:
        for hn in HOR:
            W = rejilla(sim, hn, 0)
            for v in sigmas:
                s = sucesos(W, v, hn)
                ev = {"TP_L11": s["L11"][0], "TP_C11": s["C11"][0], "TP_L21": s["L21"][0], "TP_C21": s["C21"][0],
                      "toca11": s["toca11"], "toca21": s["toca21"]}
                val = W["ok"] & (W["idx"][v][:, 0] >= 0) & (W["terc"][v] >= 0)
                terc = W["terc"][v]
                cn = np.cumsum(val)
                cnt = [np.cumsum(val & (terc == k)) for k in range(3)]
                for nombre, e in ev.items():
                    e = e & val
                    ce = np.cumsum(e)
                    cet = [np.cumsum(e & (terc == k)) for k in range(3)]
                    p_inc = np.full(len(val), np.nan)
                    p_inc[2:] = np.where(cn[:-2] >= 30, div(ce[:-2], cn[:-2]), np.nan)
                    p_con = p_inc.copy()
                    for k in range(3):
                        pk = np.full(len(val), np.nan)
                        pk[2:] = np.where(cnt[k][:-2] >= 20, div(cet[k][:-2], cnt[k][:-2]), np.nan)
                        usa = (terc == k) & np.isfinite(pk)
                        p_con[usa] = pk[usa]
                    m = val & (W["tr"] == eval_tramo) & np.isfinite(p_inc)
                    n = int(m.sum())
                    if n < 12:
                        continue
                    y = e[m].astype(float)
                    b_con, b_inc, b_rw = (p_con[m] - y) ** 2, (p_inc[m] - y) ** 2, (P_RW[nombre] - y) ** 2
                    S, R = boot(W["mes"][m], np.stack([b_con, b_inc, b_rw, np.ones(n)], axis=1))
                    r1 = resume((S[1] - S[2]) / n, (R[:, 1] - R[:, 2]) / R[:, 3])
                    r2 = resume((S[0] - S[1]) / n, (R[:, 0] - R[:, 1]) / R[:, 3])
                    pr = prereg or "SI"
                    anota(f"{fam}-INC-{VAR[v]}", "Brier(frecuencia pasada incondicional) - Brier(paseo) = 0", VAR[v],
                          f"{sim} {hn} {nom} {nombre}", n, "dif. de Brier", r1, prereg=pr if v else pr + " (A: replica)" if eval_tramo == 3 else pr)
                    anota(f"{fam}-COND-{VAR[v]}", "Brier(frecuencia pasada por tercil de sigma) - Brier(incondicional) = 0", VAR[v],
                          f"{sim} {hn} {nom} {nombre}", n, "dif. de Brier", r2, prereg=pr if v else pr + " (A: replica)" if eval_tramo == 3 else pr)
                    filas.append([sim, hn, VAR[v], nom, nombre, n, float(y.mean()), P_RW[nombre], S[0] / n, S[1] / n, S[2] / n,
                                  r1[0], r1[1], r1[2], r1[3], r2[0], r2[1], r2[2], r2[3]])
    escribe(f"brier{sufijo}.tsv", ["simbolo", "horizonte", "sigma", "evaluado_en", "suceso", "n", "frecuencia", "p_paseo",
                                  "brier_tercil", "brier_incond", "brier_paseo", "inc_menos_paseo", "inf", "sup", "p",
                                  "tercil_menos_inc", "inf2", "sup2", "p2"], filas)
    return filas


def horas_seccion(muestra, sigmas, fam, sufijo=""):
    filas = []
    for sim in SIMS:
        for hn in HOR:
            for v in sigmas:
                meses, bloques, ns = [], [], []
                for j, H in enumerate(OFFS):
                    W = rejilla(sim, hn, (H % 8) if hn == "8h" else H)
                    m = W["ok"] & (W["idx"][v][:, 0] >= 0) & (W["terc"][v] >= 0) & en_muestra(W, muestra) & (W["hora"] == H)
                    toca = sucesos(W, v, hn)["toca11"]
                    c = np.concatenate([np.stack([toca & m, m], axis=1).astype(float), cols_tercil(toca, W["terc"][v], m)], axis=1)[m]
                    ancho = np.zeros((len(c), 6 * len(OFFS)))
                    ancho[:, 6 * j:6 * j + 6] = c
                    meses.append(W["mes"][m])
                    bloques.append(ancho)
                    ns.append(int(m.sum()))
                if min(ns) < 12:
                    continue
                S, R = boot(np.concatenate(meses), np.concatenate(bloques))
                tasa = lambda X, j: 100 * div(X[..., 6 * j], X[..., 6 * j + 1])  # noqa: E731
                dter = lambda X, j: dif_tercil(X[..., 6 * j + 2:6 * j + 6])  # noqa: E731
                for j, H in enumerate(OFFS):
                    rt = resume(tasa(S, j), tasa(R, j))
                    rd = resume(dter(S, j), dter(R, j))
                    r1 = r2 = (NAN, NAN, NAN, NAN)
                    if j:
                        r1 = resume(tasa(S, j) - tasa(S, 0), tasa(R, j) - tasa(R, 0))
                        r2 = resume(dter(S, j) - dter(S, 0), dter(R, j) - dter(R, 0))
                        anota(f"{fam}-TASA-{VAR[v]}", "P(tocar 1 sigma) con inicio a la hora H - con inicio a las 00Z = 0", VAR[v],
                              f"{sim} {hn} {muestra} {H:02d}Z", ns[j] + ns[0], "dif. en puntos", r1)
                        anota(f"{fam}-CAL-{VAR[v]}", "dif. de terciles con inicio a la hora H - a las 00Z = 0", VAR[v],
                              f"{sim} {hn} {muestra} {H:02d}Z", ns[j] + ns[0], "dif. en puntos", r2)
                    filas.append([sim, hn, VAR[v], muestra, f"{H:02d}Z", ns[j], rt[0], rt[1], rt[2], rd[0], rd[1], rd[2],
                                  r1[0], r1[1], r1[2], r1[3], r2[0], r2[1], r2[2], r2[3]])
    escribe(f"horas{sufijo}.tsv", ["simbolo", "horizonte", "sigma", "muestra", "hora", "n", "toca", "toca_inf", "toca_sup",
                                  "dif_terciles", "dt_inf", "dt_sup", "toca_menos_00Z", "inf", "sup", "p", "dt_menos_00Z", "inf2",
                                  "sup2", "p2"], filas)
    return filas


def costes_seccion(muestra, sigmas, sufijo=""):
    filas = []
    for sim in SIMS:
        for hn in HOR:
            W = rejilla(sim, hn, 0)
            for v in sigmas:
                s = sucesos(W, v, hn)
                m = W["ok"] & (W["idx"][v][:, 0] >= 0) & en_muestra(W, muestra)
                n = int(m.sum())
                if n < 12:
                    continue
                sg = np.sqrt(W["sig2"][v])
                for e, (u, dd, lado) in ESQ.items():
                    tp, sl, _amb = s[e]
                    ret = 1e4 * np.where(tp, u * sg, np.where(sl, -dd * sg, lado * W["retfin"]))[m]
                    S, R = boot(W["mes"][m], np.stack([ret, np.ones(n)], axis=1))
                    r = resume(S[0] / n, R[:, 0] / R[:, 1])
                    filas.append([sim, hn, VAR[v], muestra, e, n, r[0], r[1], r[2], r[0] - 11, r[1] - 11, r[2] - 11, r[0] - 13,
                                  1e4 * float(np.median(sg[m]))])
    escribe(f"costes{sufijo}.tsv", ["simbolo", "horizonte", "sigma", "muestra", "esquema", "n", "bruto_pb", "inf", "sup",
                                   "neto11_pb", "neto_inf", "neto_sup", "estres13_pb", "sigma_mediana_pb"], filas)
    return filas


def corto(filas, cols, filtro, tope=40):
    k = 0
    for f in filas:
        if filtro(f) and k < tope:
            print("  " + " ".join((x if isinstance(x, str) else (f"{x:+.3g}" if isinstance(x, float) else str(x))) for x in (f[c] for c in cols)))
            k += 1


# ---------------------------------------------------------------- fases
def fase_seleccion():
    comprueba_remuestreo()
    replica()
    pruebas = {("8h", "AJ"): ("AS",), ("8h", "D"): ("AS",), ("8h", "DH"): ("AS",), ("1d", "AJ"): ("AS",), ("1d", "DH"): ("AS",)}
    for hn in ("3d", "9d"):
        for v in ("AJ", "D", "DH", "I"):
            pruebas[(hn, v)] = ("AS",)
    filas, sesgo, medias = qlike_seccion(("AS", "ajuste", "seleccion"), "M2-QL", pruebas)
    escribe("ql.tsv", ["simbolo", "horizonte", "variante", "muestra", "n_anclas", "n_efectivo", "qlike", "dif_vs_A", "inf", "sup", "p"], filas)
    escribe("sesgo_tercil.tsv", ["simbolo", "horizonte", "variante", "muestra", "tercil", "n", "mediaRV_entre_media_sigma2", "media_ln_RV_sigma2"], sesgo)
    p_var = {v: float(np.mean([medias[("AS", s, hn, v)] for s in SIMS for hn in ("3d", "9d")])) for v in ("AJ", "D", "DH", "I")}
    p_var["A"] = float(np.mean([medias[("AS", s, hn, "A")] for s in SIMS for hn in ("3d", "9d")]))
    sigma_var = min(("AJ", "D", "DH", "I"), key=lambda v: p_var[v])
    print("QLIKE medio AS (3 d y 9 d, 3 simbolos):", {k: round(x, 4) for k, x in p_var.items()}, "-> sigma_var =", sigma_var)
    print("QLIKE AS por horizonte (media de 3 simbolos):", {hn: {v: round(float(np.mean([medias[('AS', s, hn, v)] for s in SIMS])), 4) for v in VAR[:5]} for hn in HOR})
    print("sesgo media RV / media sigma^2 por tercil (bajo, medio, alto), AS, BTC:")
    for hn in HOR:
        print("  " + hn + " " + " | ".join(v + " " + "/".join(f"{f[6]:.2f}" for f in sesgo if f[0] == "BTCUSDT" and f[1] == hn and f[2] == v and f[3] == "AS") for v in VAR[:5]))

    difs = cal_seccion("AS", range(6), "M2-CAL", HOR)
    punt = {v: float(np.mean([abs(difs[(s, hn, v)]) for s in SIMS for hn in ("1d", "3d", "9d")])) for v in VAR}
    orden = ("D", "DH", "I", "AJ", "E")
    mejor = min(punt[v] for v in orden)
    sigma_bar = next(v for v in orden if punt[v] <= mejor + 0.5)
    print("media de |dif. de terciles| AS (1 d, 3 d, 9 d x 3 simbolos):", {k: round(x, 2) for k, x in punt.items()}, "-> sigma_bar =", sigma_bar)
    for hn in HOR:
        print(f"  dif. terciles AS {hn}: " + " | ".join(v + " " + "/".join(f"{difs[(s, hn, v)]:+.0f}" for s in SIMS) for v in VAR))
    os.makedirs(TAB, exist_ok=True)
    with open(f"{TAB}/eleccion.json", "w") as f:
        json.dump({"sigma_bar": sigma_bar, "sigma_var": sigma_var, "puntuacion_calibracion": punt, "qlike_3d_9d": p_var,
                   "muestra": "ajuste+seleccion (final <= 2025-07-01)", "hora_utc": dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")}, f, indent=1)
    sig = sorted({0, VAR.index(sigma_bar)})
    n_amb = tasas_seccion(("AS", "ajuste", "seleccion"), sig, "M2-TASA")
    print("ambiguas a 1 min (filas esquema x ventana, A y sigma_bar, AS):", n_amb)
    fb = brier_seccion(2, sig, "M2-BRIER")
    print("Brier seleccion, BTC (sigma, horizonte, suceso, n, frec, brier tercil/incond/paseo, inc-paseo, p, tercil-inc, p):")
    corto(fb, (2, 1, 4, 5, 6, 8, 9, 10, 11, 14, 15, 18), lambda f: f[0] == "BTCUSDT" and f[4] in ("TP_L11", "toca11", "TP_L21"))
    fh = horas_seccion("AS", sig, "M2-HORA")
    print("horas AS, BTC (sigma, horizonte, hora, n, toca, dif terciles, toca-00Z, p, dt-00Z, p):")
    corto(fh, (2, 1, 4, 5, 6, 9, 12, 15, 16, 19), lambda f: f[0] == "BTCUSDT", tope=48)
    costes_seccion("AS", sig)
    print("hipotesis (previas, nuevas, por familia):", cierra_hipotesis("seleccion"))


def fase_sellado():
    cerrojo = f"{PRIV}/SELLADO_MIRADO.json"
    if not ENSAYO and os.path.exists(cerrojo):
        raise SystemExit("el sellado ya se miro una vez: " + open(cerrojo).read())
    el = json.load(open(f"{M2}/tablas/eleccion.json"))
    vb, vv = VAR.index(el["sigma_bar"]), VAR.index(el["sigma_var"])
    if not ENSAYO:
        with open(cerrojo, "w") as f:
            json.dump({"abierto_utc": dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"), "eleccion": el}, f)
    # S-CAL: 9 por simbolo + 3 medias + 3 pareadas (A - sigma_bar), ventanas comunes a A y sigma_bar
    filas, dec = [], {}
    familias_cal = [(vb, "M2-S-CAL")] + ([(vv, "M2-S-CAL-VAR")] if vv != vb else [])   # la segunda: enmienda 1
    for (vb, fam_cal), hn in [(x, y) for x in familias_cal for y in ("8h", "1d", "3d", "9d")]:
        nom_v = VAR[vb]
        meses, bloques, ns = [], [], []
        for j, sim in enumerate(SIMS):
            W = rejilla(sim, hn, 0)
            m = W["ok"] & (W["tr"] == TR_SELLADO)
            for v in (0, vb):
                m = m & (W["idx"][v][:, 0] >= 0) & (W["terc"][v] >= 0)
            c = np.concatenate([cols_tercil(sucesos(W, v, hn)["toca11"], W["terc"][v], m) for v in (vb, 0)], axis=1)[m]
            ancho = np.zeros((len(c), 24))
            ancho[:, 8 * j:8 * j + 8] = c
            meses.append(W["mes"][m])
            bloques.append(ancho)
            ns.append(int(m.sum()))
        S, R = boot(np.concatenate(meses), np.concatenate(bloques))
        d_bar = lambda X, j: dif_tercil(X[..., 8 * j:8 * j + 4])  # noqa: E731
        d_a = lambda X, j: dif_tercil(X[..., 8 * j + 4:8 * j + 8])  # noqa: E731
        pr = "SI" if hn != "8h" else "EXPLORATORIO"
        for j, sim in enumerate(SIMS):
            r = resume(d_bar(S, j), d_bar(R, j))
            ra = resume(d_a(S, j), d_a(R, j))
            anota(fam_cal if hn != "8h" else fam_cal + "-8h", "sigma corregida: P(tocar 1 sigma) tercil bajo - alto = 0", nom_v,
                  f"{sim} {hn} SELLADO", ns[j], "dif. de toque en puntos", r, prereg=pr)
            filas.append([sim, hn, nom_v, ns[j], r[0], r[1], r[2], r[3], ra[0], ra[1], ra[2], int(S[8 * j + 1]), int(S[8 * j + 3]), float(np.isfinite(d_bar(R, j)).mean())])
        media = lambda X, fn: sum(fn(X, j) for j in range(3)) / 3  # noqa: E731
        rm = resume(media(S, d_bar), media(R, d_bar))
        rma = resume(media(S, d_a), media(R, d_a))
        rp = resume(media(S, d_a) - media(S, d_bar), media(R, d_a) - media(R, d_bar))
        anota(fam_cal if hn != "8h" else fam_cal + "-8h", "sigma corregida: media de los 3 simbolos de la dif. de terciles = 0", nom_v,
              f"media {hn} SELLADO", sum(ns), "dif. de toque en puntos", rm, prereg=pr)
        anota(fam_cal if hn != "8h" else fam_cal + "-8h", "pareada: dif. de terciles con A - con la sigma corregida = 0 (media de 3 simbolos)",
              f"A - {nom_v}", f"media {hn} SELLADO", sum(ns), "dif. en puntos", rp, prereg=pr)
        filas.append(["media", hn, nom_v, sum(ns), rm[0], rm[1], rm[2], rm[3], rma[0], rma[1], rma[2]])
        filas.append(["pareada A-corregida", hn, nom_v, sum(ns), rp[0], rp[1], rp[2], rp[3], NAN, NAN, NAN])
        dec[(fam_cal, hn)] = (len(HIP) - 2, len(HIP) - 1, rm, rp)
    vb = VAR.index(el["sigma_bar"])
    escribe(f"cal{SUF}.tsv", ["simbolo", "horizonte", "sigma", "n", "dif", "inf", "sup", "p", "dif_A", "A_inf", "A_sup", "n_bajo", "n_alto", "replicas_validas"], filas)
    # S-QL
    pruebas = {(hn, el["sigma_var"]): ("SELLADO",) for hn in ("8h", "1d", "3d", "9d")}
    fq, sesgo, medias = qlike_seccion(("SELLADO",), "M2-S-QL", pruebas, prereg_extra={"8h": "EXPLORATORIO", "1d": "EXPLORATORIO"})
    escribe(f"ql{SUF}.tsv", ["simbolo", "horizonte", "variante", "muestra", "n_anclas", "n_efectivo", "qlike", "dif_vs_A", "inf", "sup", "p"],
            [f for f in fq if f[2] in ("A", el["sigma_var"], el["sigma_bar"])])
    escribe(f"sesgo_tercil{SUF}.tsv", ["simbolo", "horizonte", "variante", "muestra", "tercil", "n", "mediaRV_entre_media_sigma2", "media_ln_RV_sigma2"],
            [f for f in sesgo if f[2] in ("A", el["sigma_var"], el["sigma_bar"])])
    for i, h in enumerate(HIP):
        if h["familia"] == "M2-S-QL" and h["preregistrada"] == "EXPLORATORIO":
            h["familia"] = "M2-S-QL-EXP"
    sig = sorted({0, vb})
    tasas_seccion(("SELLADO",), [vb], "M2-S-TASA", sufijo=SUF)
    fb = brier_seccion(TR_SELLADO, sig, "M2-S-BRIER", sufijo=SUF)
    fh = horas_seccion("SELLADO", [vb], "M2-S-HORA", sufijo=SUF)
    costes_seccion("SELLADO", [vb], sufijo=SUF)
    prev, nuevas, fams = cierra_hipotesis("sellado", ruta=f"{PRIV}/HIPOTESIS_ensayo.tsv" if ENSAYO else None)
    # decision preregistrada por horizonte (necesita las p de Holm ya calculadas)
    print("SELLADO · sigma_bar =", el["sigma_bar"], "· sigma_var =", el["sigma_var"])
    for fam_cal, hn in [(x[1], y) for x in familias_cal for y in ("1d", "3d", "9d")]:
        im, ip, rm, rp = dec[(fam_cal, hn)]
        hm, hp = HIP[im].get("p_holm", NAN), HIP[ip].get("p_holm", NAN)
        if rm[1] > -5 and rm[2] < 5:
            d = "ELIMINA"
        elif hm < 0.05:
            d = "NO ELIMINA"
        elif hp < 0.05 and rp[0] > 0:
            d = "REDUCE"
        else:
            d = "INCONCLUSO"
        print(f"  {fam_cal} {hn}: media sigma corregida {rm[0]:+.1f} [{rm[1]:+.1f},{rm[2]:+.1f}] p Holm {hm:.3f} | pareada A - bar {rp[0]:+.1f} [{rp[1]:+.1f},{rp[2]:+.1f}] p Holm {hp:.3f} -> {d}")
    print("  S-CAL filas (simbolo, h, n, dif, IC, p, dif con A):")
    corto(filas, (0, 1, 2, 3, 4, 5, 6, 7, 8), lambda f: True, tope=60)
    print("  S-QL (simbolo, h, variante, n, qlike, dif vs A, IC, p):")
    corto([f for f in fq if f[2] in ("A", el["sigma_var"])], (0, 1, 2, 4, 6, 7, 8, 9, 10), lambda f: True)
    print("  Brier SELLADO, BTC:")
    corto(fb, (2, 1, 4, 5, 6, 8, 9, 10, 11, 14, 15, 18), lambda f: f[0] == "BTCUSDT" and f[4] in ("TP_L11", "toca11", "TP_L21"))
    print("  horas SELLADO, BTC:")
    corto(fh, (2, 1, 4, 5, 6, 9, 12, 15, 16, 19), lambda f: f[0] == "BTCUSDT", tope=30)
    print("hipotesis (previas, nuevas, por familia):", prev, nuevas, fams)


if __name__ == "__main__":
    for s in SIMS:
        z = np.load(f"{PRIV}/detalle_{s}.npz")
        DET[s] = {k: z[k] for k in z.files}
    ENSAYO = sys.argv[1] == "ensayo"
    if ENSAYO:      # mismo codigo que la fase sellado, pero sobre el tramo de SELECCION y sin tocar repo ni cerrojo
        TR_SELLADO, SUF, TAB = 2, "_ensayo", f"{PRIV}/ensayo"
    {"seleccion": fase_seleccion, "sellado": fase_sellado, "ensayo": fase_sellado}[sys.argv[1]]()
