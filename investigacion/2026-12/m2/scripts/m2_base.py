"""M2 · base por evento: sigmas previstas (6 variantes), RV posterior y primer toque de cada ancla diaria.

Para cada simbolo, cada hora de inicio (0, 4, ..., 20 Z) y cada horizonte (8 h, 1 d, 3 d, 9 d) deja en
/datos/investigacion/fable-1216/m2/detalle_<SIMBOLO>.npz, por ancla (un ancla por dia y hora): entrada, sigma^2 de
cada variante, tercil con cortes del pasado, RV posterior, excursiones y los indices del primer minuto en que el
precio toca +-1 y +-2 sigmas. No imprime ningun resultado: solo comprobaciones contra comun/har_*.tsv y recuentos.
Codigo propio (no usa las medidas de lib_medidas). Uso: m2_base.py [SIMBOLO ...]
"""
import math
import os
import sys
import time

import numpy as np
import pandas as pd

COMUN = "/datos/investigacion/fable-1216/comun"
PRIV = "/datos/investigacion/fable-1216/m2"
DIA = 86400
HOR = {"8h": 28800, "1d": 86400, "3d": 259200, "9d": 777600}
OFFS = (0, 4, 8, 12, 16, 20)
VAR = ("A", "AJ", "D", "DH", "I", "E")
NAN = float("nan")


def p_paseo(arriba: float, abajo: float, terminos: int = 60) -> float:
    """P(un browniano estandar toque +arriba antes que -abajo y antes de t = 1)."""
    largo = arriba + abajo
    x = abajo
    tot = x / largo
    for n in range(1, terminos + 1):
        tot += 2 * (-1) ** n / (n * math.pi) * math.sin(n * math.pi * x / largo) * math.exp(-(n * math.pi) ** 2 / (2 * largo**2))
    return tot


P_TOCA_1 = 2 * p_paseo(1, 1)


def rejilla5(t, c):
    """Cierres de 5 min -> r^2 en rejilla densa (NaN si falta el cubo o su anterior) y sumas acumuladas."""
    k = t - t % 300
    fin = np.flatnonzero(np.concatenate([k[1:] != k[:-1], [True]]))
    t5, c5 = k[fin], c[fin]
    g0 = int(t5[0])
    n = int((t5[-1] - g0) // 300 + 1)
    denso = np.full(n, np.nan)
    r = np.log(c5[1:] / c5[:-1])
    ok = (t5[1:] - t5[:-1]) == 300
    denso[((t5[1:] - g0) // 300)[ok]] = r[ok] ** 2
    cs = np.concatenate([[0.0], np.cumsum(np.nan_to_num(denso))])
    cn = np.concatenate([[0], np.cumsum(~np.isnan(denso))])
    return g0, cs, cn, int(t5[-1])


def rv_ventana(g0, cs, cn, a, b):
    """Suma de r^2 y numero de retornos validos de los cubos con inicio en [a, b)."""
    tope = len(cs) - 1
    ia = np.clip((np.asarray(a) - g0) // 300, 0, tope)
    ib = np.clip((np.asarray(b) - g0) // 300, 0, tope)
    return cs[ib] - cs[ia], cn[ib] - cn[ia]


def mes_de(a):
    return (np.asarray(a) // DIA).astype("datetime64[D]").astype("datetime64[M]").astype(np.int64)


def ajusta(a, X, y, h, min_ent=365):
    """Regresion expansiva de y sobre X con reentreno al cambiar el mes del ancla. Para el ancla i solo entran filas
    k < i (k >= 30) con a_k + h <= a_i (objetivo ya conocido) y datos completos. Devuelve prevision, varianza
    residual, factor de Duan del tercil de la prevision, cuantil 1 - P_TOCA_1 de los residuos y los coeficientes."""
    n = len(a)
    mes = mes_de(a)
    ok = np.isfinite(y) & np.isfinite(X).all(axis=1)
    ok[:30] = False
    conocido = a + h
    f, s2, duan, q = (np.full(n, np.nan) for _ in range(4))
    betas = np.full((n, X.shape[1]), np.nan)
    mes_fit = None
    for i in range(30, n):
        if not np.isfinite(X[i]).all():
            continue
        if mes[i] != mes_fit:
            m = ok[:i] & (conocido[:i] <= a[i])
            if int(m.sum()) < min_ent:
                continue
            A, b = X[:i][m], y[:i][m]
            beta = np.linalg.lstsq(A, b, rcond=None)[0]
            fit = A @ beta
            res = b - fit
            s2v = float(np.mean(res**2))
            cortes = np.quantile(fit, [1 / 3, 2 / 3])
            g = np.digitize(fit, cortes)
            S = [float(np.mean(np.exp(res[g == k]))) for k in range(3)]
            qv = float(np.quantile(res, 1 - P_TOCA_1))
            mes_fit = mes[i]
        fi = float(X[i] @ beta)
        f[i], s2[i], q[i] = fi, s2v, qv
        duan[i] = S[int(np.digitize(fi, cortes))]
        betas[i] = beta
    return f, s2, duan, q, betas


def iterado(L, betas, s2, pasos):
    """Suma de exp(prevision + s2/2) de `pasos` dias iterando el HAR de 1 d con sus propias previsiones."""
    n = len(L)
    out = np.full(n, np.nan)
    for i in range(30, n):
        b = betas[i]
        if not np.isfinite(b[0]):
            continue
        hist = list(L[i - 30:i])
        tot = 0.0
        for _ in range(pasos):
            fk = b[0] + b[1] * hist[-1] + b[2] * sum(hist[-7:]) / 7 + b[3] * sum(hist[-30:]) / 30
            tot += math.exp(fk + s2[i] / 2)
            hist.append(fk)
        out[i] = tot
    return out


def terciles_pasado(x, ventana=365, minimo=90):
    """Tercil (0 bajo, 1, 2 alto; -1 sin dato) de cada valor frente a los cuantiles 1/3 y 2/3 de los `ventana`
    valores ANTERIORES de la misma serie (minimo `minimo`)."""
    s = pd.Series(x)
    q1 = s.rolling(ventana, min_periods=minimo).quantile(1 / 3).shift(1).to_numpy()
    q2 = s.rolling(ventana, min_periods=minimo).quantile(2 / 3).shift(1).to_numpy()
    out = np.full(len(x), -1, dtype=np.int8)
    ok = np.isfinite(x) & np.isfinite(q1) & np.isfinite(q2)
    out[ok] = 1
    out[ok & (x < q1)] = 0
    out[ok & (x >= q2)] = 2
    return out


def corre(sim):
    t_ini = time.time()
    z = np.load(f"{COMUN}/k1m_{sim}.npz")
    t = z["t"].astype(np.int64)
    lo_, lh, ll, lc = np.log(z["o"]), np.log(z["h"]), np.log(z["l"]), np.log(z["c"])
    g0, cs, cn, t5_fin = rejilla5(t, z["c"])
    dia0, dia1 = int(t[0] // DIA), int(t[-1] // DIA)
    dias = np.arange(dia0, dia1 + 1, dtype=np.int64)
    sin_huecos = bool(np.all(np.diff(t) == 60))
    sal = {}
    fA = {}          # dia UTC -> (f1, s2) del HAR de 1 d con dias UTC (variante A en todas las horas)
    recuento = []
    for off in OFFS:
        a_todas = dias * DIA + off * 3600
        rv, nr = rv_ventana(g0, cs, cn, a_todas, a_todas + DIA)
        val = nr >= 250
        a = a_todas[val]
        L = np.log(rv[val])
        n = len(a)
        c0 = np.concatenate([[0.0], np.cumsum(L)])
        X = np.full((n, 4), np.nan)
        for i in range(30, n):
            X[i] = (1.0, L[i - 1], (c0[i] - c0[i - 7]) / 7, (c0[i] - c0[i - 30]) / 30)
        f1, s21, _d, _q, b1 = ajusta(a, X, L, DIA)
        if off == 0:
            for i in range(n):
                if np.isfinite(f1[i]):
                    fA[int(a[i] // DIA)] = (f1[i], s21[i])
            har = pd.read_csv(f"{COMUN}/har_{sim}.tsv", sep="\t")
            mio = pd.DataFrame({"dia": a // DIA, "rv_m": rv[val], "f_m": f1, "s2_m": s21})
            j = har.merge(mio, on="dia", how="outer", indicator=True)
            amb = j[j["_merge"] == "both"]
            print(f"{sim} contraste con har.tsv: dias {len(har)} / mios {len(mio)} / comunes {len(amb)} | "
                  f"max|rv rel| {np.nanmax(np.abs(amb.rv_m / amb.rv - 1)):.2e} | "
                  f"max|f_har| {np.nanmax(np.abs(amb.f_m - amb.f_har)):.2e} | max|s2| {np.nanmax(np.abs(amb.s2_m - amb.s2_resid)):.2e} | "
                  f"previsiones {int(np.isfinite(amb.f_har).sum())} / mias {int(np.isfinite(amb.f_m).sum())}", flush=True)
        fa = np.array([fA.get(int(x // DIA), (NAN, NAN))[0] for x in a])
        s2a = np.array([fA.get(int(x // DIA), (NAN, NAN))[1] for x in a])
        for hn, h in HOR.items():
            hd = h / DIA
            nmin = h // 60
            # ---- paso 1: RV posterior y excursiones de cada ancla
            rvh, n5 = rv_ventana(g0, cs, cn, a, a + h)
            rvh = np.where(n5 == h // 300, rvh, np.nan)
            ia = (a - t[0]) // 60 if sin_huecos else np.searchsorted(t, a)
            valido = np.zeros(n, dtype=bool)
            mfe, mae, retfin = (np.full(n, np.nan) for _ in range(3))
            for i in range(n):
                p = int(ia[i])
                if p < 0 or p + nmin > len(t) or t[p] != a[i] or t[p + nmin - 1] != a[i] + (nmin - 1) * 60:
                    continue
                if a[i] + h > t5_fin:      # misma condicion de fin que el asistente
                    continue
                e = lo_[p]
                valido[i] = True
                mfe[i] = lh[p:p + nmin].max() - e
                mae[i] = ll[p:p + nmin].min() - e
                retfin[i] = lc[p + nmin - 1] - e
            M = np.maximum(mfe, -mae)
            # ---- previsiones
            sig2 = np.full((len(VAR), n), np.nan)
            sig2[0] = hd * np.exp(fa)
            sig2[1] = hd * np.exp(fa + s2a / 2)
            if hn == "1d":
                fh, s2h, duan = f1, s21, _d
            else:
                fh, s2h, duan, _qq, _bb = ajusta(a, X, np.log(rvh / hd), h)
            sig2[2] = hd * np.exp(fh + s2h / 2)
            sig2[3] = hd * np.exp(fh) * duan
            sig2[4] = iterado(L, b1, s21, int(hd)) if hd > 1 else sig2[2]
            with np.errstate(divide="ignore", invalid="ignore"):
                lnM = np.where(M > 0, np.log(M), np.nan)
            g, _s, _dd, q, _bb = ajusta(a, X, lnM, h)
            sig2[5] = np.exp(g + q) ** 2
            terc = np.stack([terciles_pasado(sig2[v]) for v in range(len(VAR))])
            # ---- paso 2: primer minuto en que se toca +-1 y +-2 sigmas (nmin = no se toca; -1 = sin dato)
            idx = np.full((len(VAR), n, 4), -1, dtype=np.int32)
            sg = np.sqrt(sig2)
            for i in range(n):
                if not valido[i]:
                    continue
                p = int(ia[i])
                e = lo_[p]
                cmx = np.maximum.accumulate(lh[p:p + nmin] - e)
                cmn = np.maximum.accumulate(e - ll[p:p + nmin])
                s = sg[:, i]
                bien = np.isfinite(s)
                thr = np.where(bien, s, 1.0)
                r = np.stack([np.searchsorted(cmx, thr), np.searchsorted(cmn, thr),
                              np.searchsorted(cmx, 2 * thr), np.searchsorted(cmn, 2 * thr)], axis=1)
                r[~bien] = -1
                idx[:, i, :] = r
            pre = f"{off}_{hn}_"
            sal.update({pre + "a": a, pre + "valido": valido, pre + "rv": rvh, pre + "mfe": mfe, pre + "mae": mae,
                        pre + "retfin": retfin, pre + "sig2": sig2, pre + "terc": terc, pre + "idx": idx})
            recuento.append(f"{off:02d}Z {hn}: anclas {n}, completas {int(valido.sum())}, con las 6 sigmas "
                            f"{int((np.isfinite(sig2).all(axis=0) & valido).sum())}")
    os.makedirs(PRIV, exist_ok=True)
    np.savez_compressed(f"{PRIV}/detalle_{sim}.npz", **sal)
    print(f"{sim}: {len(sal)} matrices, {time.time() - t_ini:.0f} s | " + " | ".join(recuento[:4]), flush=True)


if __name__ == "__main__":
    print(f"paseo: tocar 1 sigma {P_TOCA_1:.4f}, TP 1:1 {p_paseo(1, 1):.4f}, TP 2:1 {p_paseo(2, 1):.4f}, SL 2:1 {p_paseo(1, 2):.4f}")
    for s in sys.argv[1:] or ["BTCUSDT", "ETHUSDT", "SOLUSDT"]:
        corre(s)
