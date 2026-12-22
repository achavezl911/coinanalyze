"""Banco T56-Q1..Q5. Cada pregunta deja su fila principal en resultados/q56_familia.tsv y sus tablas aparte."""
import datetime as dt
import sys

import numpy as np
from avisos import (
    Vista,
    beta7,
    cae_por_futuros,
    cambio_oi15,
    cascada,
    horas,
    mueve15,
    rafaga,
    subida,
)
from c_correl import corr_filas, lleno, segundos_mes
from lib import (
    CAB_FAMILIA,
    SALIDA,
    SIMBOLOS,
    N,
    acumula,
    boot_fun,
    boot_media,
    carga,
    desfase_ny,
    dia_semana,
    dif_medias,
    escribe,
    familia,
    idx,
    idx_a_ny,
    mes,
    movil,
    muestra,
    ny_a_idx,
    suma,
)
from scipy.stats import spearmanr
from segundos import MESES

AMBAS = ("ajuste", "seleccion")
SALE = (5.5 + 0.5 + 0.25)  # una pata: comision, medio diferencial y deslizamiento


def sesion(i, ny):
    i = np.minimum(i, N - 1)
    d, m = dia_semana(i), i % 1440
    loc = m + ny[i]
    out = np.full(i.size, "noche", dtype="U13")
    out[(m < 480)] = "Asia"
    out[(m >= 480) & (loc < 570)] = "Europa"
    out[(loc >= 570) & (loc < 960)] = "EE. UU."
    out[d >= 5] = "fin de semana"
    return out


def alcanza(y, i, g, lado, h=60):
    """¿Un maximo o minimo de 1 min de y avanza g (log) en `lado` en los h minutos desde i?"""
    out = np.full(i.size, np.nan)
    for k in range(i.size):
        a = i[k]
        if a + h > y.n or not np.isfinite(y.lc[a - 1]):
            continue
        x = y.lh[a:a + h] if lado[k] > 0 else y.ll[a:a + h]
        x = x[np.isfinite(x)]
        if x.size >= 0.9 * h:
            ext = x.max() - y.lc[a - 1] if lado[k] > 0 else y.lc[a - 1] - x.min()
            out[k] = float(ext >= g[k])
    return out


def q1(v, ny):
    b = v["BTC"]
    i, z = mueve15(b)
    q = (i > 1440 * 60) & (i + 60 <= b.n)
    i, z = i[q], z[q]
    # preregistrado: control sin aviso en +-2 h. Lo de DESPUES condiciona al futuro (elige horas que acabaron tranquilas) y sube la
    # ventaja; por eso se publica al lado la misma cuenta sin avisos solo en las 2 h ANTERIORES (EXPLORATORIO)
    ocupado, previo = np.zeros(b.n + 1, bool), np.zeros(b.n + 1, bool)
    for x in i:
        ocupado[max(0, x - 120):x + 120] = True
        previo[x:x + 120] = True
    sens = []
    celdas, tabla = {}, []
    for s in ("ETH", "SOL"):
        y = v[s]
        be = beta7(b, y)[i]
        lado = np.sign(z)
        g = lado * (be * b.rw(15)[i] - y.rw(15)[i])
        vale = np.isfinite(g)
        ya = g <= 0
        ok = vale & ~ya
        ex, esp = alcanza(y, i, g, lado), alcanza(y, i, g, -lado)
        gs = g / np.sqrt(60 * y.var24[i])
        ctrl, ctrl2 = np.full(i.size, np.nan), np.full(i.size, np.nan)
        for k in np.flatnonzero(ok):
            loc = idx_a_ny(i[k])
            c = np.array([ny_a_idx(loc.date() + dt.timedelta(days=7 * w), loc.hour, loc.minute) for w in range(-8, 9) if w])
            c = c[(c > 1441) & (c + 60 <= b.n)]
            c = c[~previo[c]]
            if c.size >= 4:
                e = alcanza(y, c, gs[k] * np.sqrt(60 * y.var24[c]), np.full(c.size, lado[k]))
                if np.isfinite(e).sum() >= 4:
                    ctrl2[k] = np.nanmean(e)
                e = e[~ocupado[c]]
                if np.isfinite(e).sum() >= 4:
                    ctrl[k] = np.nanmean(e)
        d, de = np.where(ok, ex - ctrl, np.nan), np.where(ok, ex - esp, np.nan)
        celdas[f"T56-Q1|{s}"] = (i, d)
        celdas[f"T56-Q1 espejo|{s}"] = (i, de)
        se = sesion(i, ny)
        for tramo in AMBAS:
            q = muestra(i) == tramo
            for nombre, x in (("sin aviso en 2 h antes ni despues (preregistrado)", ctrl), ("sin aviso en las 2 h anteriores", ctrl2)):
                r = boot_media(np.where(ok, ex - x, np.nan)[q], mes(i[q]))
                sens.append([s, tramo, nombre, r["n"], float(np.nanmean(x[q & ok])), r["est"], r["lo"], r["hi"]])
        m = np.isin(muestra(i), AMBAS)
        for nombre in ("todas", "Asia", "Europa", "EE. UU.", "noche", "fin de semana", "entre semana"):
            q = m & vale & ((se == nombre) | (nombre == "todas") | ((nombre == "entre semana") & (se != "fin de semana")))
            r1, r2 = boot_media(d[q], mes(i[q])), boot_media(de[q], mes(i[q]))
            o = q & ok & np.isfinite(ex)
            tabla.append([s, nombre, int(q.sum()), float(ya[q].mean()), int(o.sum()), float(np.mean(ex[o])), float(np.nanmean(ctrl[o])),
                          float(np.nanmean(esp[o])), r1["est"], r1["lo"], r1["hi"], r2["est"], r2["lo"], r2["hi"], float(np.median(g[o]) * 1e4)])
    escribe(f"{SALIDA}/q56_1_completa.tsv", ["activo", "sesion", "avisos", "ya_lo_hizo", "con_hueco", "completa_60min", "dias_al_azar", "espejo",
            "dif_azar", "lo", "hi", "dif_espejo", "lo_e", "hi_e", "hueco_mediano_pb"], tabla)
    escribe(f"{SALIDA}/q56_1_control.tsv", ["activo", "tramo", "control", "n", "completa_control", "dif", "lo", "hi"], sens)
    return celdas


def empareja(xa, ga, xb, gb, tol):
    """Uno a uno sin reemplazo: el mas parecido en x dentro del mismo grupo. Devuelve pares (a, b).

    Se recorre en orden al azar (semilla fija): en orden de tiempo los primeros anos agotaban las parejas. Quien llama mete el
    tramo de la muestra en el grupo, para no emparejar un tramo con otro.
    """
    if xa.size > xb.size:
        return empareja(xb, gb, xa, ga, tol)[:, ::-1]
    libre, pares = np.ones(xb.size, bool), []
    for k in np.random.default_rng(32052).permutation(xa.size):
        q = np.flatnonzero(libre & (gb == ga[k]) & (np.abs(xb - xa[k]) <= tol))
        if q.size:
            j = q[np.argmin(np.abs(xb[q] - xa[k]))]
            libre[j] = False
            pares.append((k, j))
    return np.array(pares, dtype=int).reshape(-1, 2)


def tramo_num(i):
    """0, 1 o 2 segun la muestra; -1 en la purga."""
    m = muestra(i, 0)
    return np.select([m == "ajuste", m == "seleccion", m == "usado"], [0, 1, 2], -1)


def q2_real(v):
    """EXPLORATORIO: las mismas caidas de BTC, partidas por liquidacion de largos de verdad sobre el volumen (donde la hay)."""
    b = v["BTC"]
    z1 = carga("BTC", "liqd1_binance_largos", "liqd1_bybit_largos", "liq5_largos", "pv")
    i, z = mueve15(b, solo=-1)
    vol = suma(acumula(z1["pv"].astype(float)), i - 15, i)
    y5 = z1["liq5_largos"].astype(float)
    w = np.flatnonzero(np.isfinite(y5))
    y5 = np.nan_to_num(y5)
    y5[:w[0]], y5[w[-1] + 5:] = np.nan, np.nan
    a5 = i // 5 * 5
    fuentes = {"publica dia 1 (Binance)": suma(acumula(z1["liqd1_binance_largos"].astype(float)), i - 15, i),
               "agregada 5 min (desde 2026-08-18)": suma(acumula(y5), a5 - 15, a5)}
    filas = []
    for nombre, liq in fuentes.items():
        x = liq / vol
        q = np.isfinite(x)
        if q.sum() < 20:
            continue
        alto = x >= np.median(x[q])
        for s in ("ETH", "SOL"):
            y = v[s]
            r = np.full(i.size, np.nan)
            for k in np.flatnonzero(q & (i + 60 <= y.n)):
                h, m = y.lh[i[k]:i[k] + 60], y.ll[i[k]:i[k] + 60]
                if np.isfinite(h).sum() >= 54:
                    r[k] = np.nanmax(h) - np.nanmin(m)
            ok = q & np.isfinite(r) & np.isfinite(y.var24[i])
            e = np.log(r / np.sqrt(60 * y.var24[i]))
            d = boot_fun(np.stack([e[ok], alto[ok].astype(float)], 1), i[ok] // 1440, dif_medias)
            filas.append([nombre, s, int((ok & alto).sum()), int((ok & ~alto).sum()), float(np.median(np.abs(z[ok & alto]))),
                          float(np.median(np.abs(z[ok & ~alto]))), float(np.median(r[ok & alto]) * 1e4), float(np.median(r[ok & ~alto]) * 1e4),
                          float(np.exp(d["est"])), float(np.exp(d["lo"])), float(np.exp(d["hi"])), "EXPLORATORIO"])
    escribe(f"{SALIDA}/q56_2_real.tsv", ["fuente", "activo", "caidas_mucha_liquidacion", "caidas_poca", "z_btc_mucha", "z_btc_poca",
            "recorrido60_mucha_pb", "recorrido60_poca_pb", "razon_recorrido_sigmas", "lo", "hi", "clase"], filas)


def q2(v, ter):
    q2_real(v)
    b = v["BTC"]
    i, z = mueve15(b, solo=-1)
    e, dx, p10 = cascada(b, i)
    q = np.isfinite(dx) & np.isfinite(p10) & (e + 60 <= b.n)
    i, z, e, dx, p10 = i[q], z[q], e[q], dx[q], p10[q]
    con, sin = dx <= p10, dx >= 0
    g = ter[np.minimum(i, b.n)]
    celdas, tabla = {}, []
    gm = g + 10 * tramo_num(i)
    pares = empareja(np.abs(z[con]), gm[con], np.abs(z[sin]), gm[sin], 0.5)
    ic, js = np.flatnonzero(con)[pares[:, 0]], np.flatnonzero(sin)[pares[:, 1]]
    for s in SIMBOLOS:
        y = v[s]
        rec, mov, sig = np.full(e.size, np.nan), np.full(e.size, np.nan), np.full(e.size, np.nan)
        for k in np.concatenate([ic, js]):
            a = e[k]
            h, m = y.lh[a:a + 60], y.ll[a:a + 60]
            if np.isfinite(h).sum() >= 54 and np.isfinite(y.lc[a - 1]) and np.isfinite(y.lc[a + 59]):
                rec[k], mov[k] = np.nanmax(h) - np.nanmin(m), abs(y.lc[a + 59] - y.lc[a - 1])
                sig[k] = np.sqrt(60 * y.var24[a])
        d = np.log(rec[ic] / sig[ic]) - np.log(rec[js] / sig[js])
        if s != "BTC":
            celdas[f"T56-Q2|{s}"] = (e[ic], d)
        m = np.isin(muestra(e[ic]), AMBAS) & np.isfinite(d)
        r = boot_media(d[m], mes(e[ic][m]))
        tabla.append([s, int(con.sum()), int(sin.sum()), r["n"], float(np.median(np.abs(z[ic][m]))), float(np.median(np.abs(z[js][m]))),
                      float(np.median(rec[ic][m]) * 1e4), float(np.median(rec[js][m]) * 1e4), float(np.median(mov[ic][m]) * 1e4),
                      float(np.median(mov[js][m]) * 1e4), float(np.exp(r["est"])), float(np.exp(r["lo"])), float(np.exp(r["hi"]))])
    escribe(f"{SALIDA}/q56_2_cascada.tsv", ["activo", "caidas_con_cascada", "caidas_sin_cascada", "pares", "z_btc_con", "z_btc_sin", "recorrido60_con_pb",
            "recorrido60_sin_pb", "movimiento60_con_pb", "movimiento60_sin_pb", "razon_recorrido_sigmas", "lo", "hi"], tabla)
    # cotejo del indicio (caida de OI) con liquidaciones de verdad
    z1 = carga("BTC", "liqd1_binance_largos", "liqd1_bybit_largos", "liq5_largos", "liqe_largos", "pv")
    d15 = cambio_oi15(b.z["oi"])
    m = np.arange(3, d15.size) * 5
    r15 = b.rw(15)[m]
    vol = suma(acumula(z1["pv"].astype(float)), m - 15, m)
    filas = []
    for nombre, x in (("publica dia 1, Binance", z1["liqd1_binance_largos"]), ("publica dia 1, Bybit", z1["liqd1_bybit_largos"]),
                      ("propia por evento", z1["liqe_largos"]), ("agregada 5 min", None)):
        if x is None:
            y5 = z1["liq5_largos"].astype(float)
            w = np.flatnonzero(np.isfinite(y5))
            y5 = np.nan_to_num(y5)
            y5[:w[0]], y5[w[-1] + 5:] = np.nan, np.nan
            liq = suma(acumula(y5), m - 15, m)
        else:
            liq = suma(acumula(x.astype(float)), m - 15, m)
        q = np.isfinite(liq) & np.isfinite(d15[3:]) & (r15 < 0) & (vol > 0)
        if q.sum() < 100:
            continue
        rho = spearmanr(-d15[3:][q], liq[q] / vol[q]).statistic
        alto = liq[q] / vol[q] >= np.quantile(liq[q] / vol[q], 0.9)
        cae = d15[3:][q] <= np.quantile(d15[3:][q], 0.1)
        filas.append([nombre, int(q.sum()), float(rho), float(alto[cae].mean()), 0.1])
    escribe(f"{SALIDA}/q56_2_cotejo.tsv", ["liquidaciones", "n_15min_con_bajada", "spearman_caida_oi", "decil_oi_que_es_decil_liquidacion", "por_azar"], filas)
    return celdas


def q3():
    filas, reg, dias = {"fut": [], "no": [], "azar": []}, [], []
    rng = np.random.default_rng(32052)
    curva = []
    for mm in [m for t in MESES.values() for m in t]:
        z = {k: segundos_mes(mm, k) for k in ("futuros_BTC", "spot_BTC", "futuros_ETH", "futuros_SOL")}
        if any(x is None for x in z.values()):
            continue
        p, s = lleno(z["futuros_BTC"]["p"]), lleno(z["spot_BTC"]["p"])
        i, fut = cae_por_futuros(p, s, z["futuros_BTC"]["d"])
        t0 = idx(mm + "-01T00:00")
        q = i + 3600 < p.size
        i, fut = i[q], fut[q]
        # control al azar: misma hora UTC, otro dia del mes, sin aviso en los 30 min ANTERIORES (exigirlo despues miraria al futuro)
        az = []
        for x in i[fut]:
            for _ in range(20):
                k = x % 86400 + 86400 * rng.integers(0, p.size // 86400)
                if 3700 < k < p.size - 3700 and not ((k - i >= 0) & (k - i <= 1800)).any():
                    az.append(k)
                    break
        grupos = (("fut", i[fut]), ("no", i[~fut]), ("azar", np.array(az, dtype=int)))
        for a in ("ETH", "SOL"):
            y = np.log(lleno(z[f"futuros_{a}"]["p"]))
            for g, xs in grupos:
                for x in xs:
                    if not np.isfinite(y[x - 31:x + 3600]).all():
                        continue  # hueco de la fuente dentro de la ventana
                    ini, tramo = y[x - 31], y[x - 1:x + 900]
                    mini = tramo.min()
                    total = ini - mini
                    mitad = np.nan
                    if total > 0:
                        cam = y[x - 31:x + 900] <= ini - total / 2
                        mitad = float(cam.argmax() - 30)
                    queda = [float(y[x + 900 - 1] - y[x + lat - 1]) * 1e4 for lat in (1, 5, 30, 60)]
                    hondo = [float(y[x + lat - 1:x + 900].min() - y[x + lat - 1]) * 1e4 for lat in (1, 5, 30, 60)]
                    hora = float(y[x + 3600 - 1] - y[x + 5 - 1]) * 1e4
                    filas[g].append((t0 + x // 60, a == "SOL", total * 1e4, mitad, *queda, *hondo, hora, (ini - y[x - 1]) * 1e4))
        dias.append((mm, int(fut.sum()), int((~fut).sum())))
        print(mm, int(fut.sum()), int((~fut).sum()), flush=True)
        if fut.sum() and mm not in MESES["usado"]:
            for a in ("BTC", "ETH", "SOL"):
                y = np.log(lleno(z[f"futuros_{a}"]["p"]))
                for seg in (-60, -30, -20, -10, -5, 0, 1, 2, 5, 10, 20, 30, 60, 120, 300, 900):
                    curva.append((mm, a, seg, float(np.nanmean(y[i[fut] + seg - 1] - y[i[fut] - 61]) * 1e4), int(fut.sum())))
    celdas = {}
    for a, nombre in ((0, "ETH"), (1, "SOL")):
        for g, x in filas.items():
            x = np.array(x, float)
            x = x[x[:, 1] == a]
            t = x[:, 0].astype(int)
            if g == "fut":
                celdas[f"T56-Q3|{nombre}"] = (t, x[:, 5])
            m = muestra(t, 0)
            for tramo in ("ajuste", "seleccion"):
                q = m == tramo
                if not q.sum():
                    continue
                for j, lat in enumerate((1, 5, 30, 60)):
                    r = boot_media(x[q, 4 + j], t[q] // 1440)
                    reg.append([nombre, g, tramo, r["n"], round(r["n_ef"], 1), lat, r["est"], r["lo"], r["hi"], -r["est"] - SALE,
                                float(np.median(x[q, 8 + j])), float(np.nanmedian(x[q, 3])), float(np.nanquantile(x[q, 3], 0.25)),
                                float(np.nanquantile(x[q, 3], 0.75)), float(np.nanmean(x[q, 3] <= 0)), float(np.median(x[q, 13])),
                                float(np.median(x[q, 2])), float(x[q, 12].mean())])
    escribe(f"{SALIDA}/q56_3_escape.tsv", ["activo", "grupo", "tramo", "n", "n_ef", "retraso_s", "queda_15min_pb", "lo", "hi", "ahorro_neto_pb",
            "minimo_restante_mediano_pb", "seg_hasta_la_mitad_mediana", "seg_p25", "seg_p75", "ya_iba_por_la_mitad", "hecho_al_avisar_mediana_pb",
            "movimiento_total_mediana_pb", "media_60min_pb"], reg)
    escribe(f"{SALIDA}/q56_3_curva.tsv", ["mes", "activo", "segundo", "acumulado_pb", "n"], curva)
    return celdas


def q4(v, ter):
    b, y = v["BTC"], v["ETH"]
    es, vale = rafaga(b)
    h = es.size
    rb, re = b.r[:h * 60].reshape(-1, 60), y.r[:h * 60].reshape(-1, 60)
    co = corr_filas(rb, re, 55)
    z = np.arctanh(np.clip(co, -0.9999, 0.9999))
    rv = np.log(np.nansum(rb**2, 1) + 1e-18)
    g = ter[np.arange(h) * 60]
    q = vale & np.isfinite(z) & (g >= 0) & (rv > -30)
    a, c = np.flatnonzero(q & es), np.flatnonzero(q & ~es)
    libre, par = np.ones(h, bool), []
    for k in a:
        lo, hi = np.searchsorted(c, [k - 720, k + 721])
        w = c[lo:hi]
        w = w[libre[w] & (g[w] == g[k]) & (np.abs(rv[w] - rv[k]) <= np.log(1.2))]
        if w.size:
            j = w[np.argmin(np.abs(rv[w] - rv[k]))]
            libre[j] = False
            par.append((k, j))
    par = np.array(par)
    d = z[par[:, 0]] - z[par[:, 1]]
    celdas = {"T56-Q4|BTC-ETH": (par[:, 0] * 60 + 60, d)}
    tabla = []
    m = muestra(np.arange(h) * 60)
    for t, n in ((-1, "todo"), (0, "calma"), (1, "medio"), (2, "movido")):
        q1 = np.isin(m, AMBAS) & q & ((g == t) | (t < 0))
        cr, sr = z[q1 & es], z[q1 & ~es]
        # formula del sesgo: correlacion esperada en rafaga si la relacion no cambia y solo sube la varianza de BTC
        r0 = np.tanh(sr.mean())
        delta = np.exp(rv[q1 & es]).mean() / np.exp(rv[q1 & ~es]).mean() - 1
        esperada = r0 * np.sqrt((1 + delta) / (1 + delta * r0**2))
        filas = np.stack([z[q1], es[q1].astype(float)], 1)
        cruda = boot_fun(filas, mes(np.flatnonzero(q1) * 60), dif_medias)
        w = np.isin(m[par[:, 0]], AMBAS) & ((g[par[:, 0]] == t) | (t < 0))
        lim = boot_media(d[w], mes(par[w, 0] * 60))
        tabla.append([n, int((q1 & es).sum()), int((q1 & ~es).sum()), float(np.tanh(cr.mean())), float(r0), float(esperada), cruda["est"], cruda["lo"],
                      cruda["hi"], lim["n"], float(np.tanh(z[par[w, 0]].mean())), float(np.tanh(z[par[w, 1]].mean())), lim["est"], lim["lo"], lim["hi"],
                      float(np.mean(co[q1 & es] < 0.5)), float(np.mean(co[q1 & ~es] < 0.5))])
    escribe(f"{SALIDA}/q56_4_correlacion.tsv", ["estado", "horas_rafaga", "horas_resto", "corr_rafaga", "corr_resto", "corr_esperada_solo_por_varianza",
            "dif_z_sin_corregir", "lo", "hi", "pares", "corr_rafaga_par", "corr_pareja", "dif_z_corregida", "lo_c", "hi_c", "rafagas_bajo_0.5",
            "resto_bajo_0.5"], tabla)
    return celdas


def q5(v):
    b = v["BTC"]
    celdas, tabla = {}, []
    for s in ("SOL", "ETH"):
        y = v[s]
        i, z, junta = subida(b, y)
        oi = y.z["oi"]
        da = np.full(i.size, np.nan)
        q = i < oi.size
        da[q] = (oi[i[q]] / oi[i[q] - 60] - 1) * 100
        h = i // 60 - 1
        fs, fp = ((2 * horas(y.z, c) - horas(y.z, w))[h] / horas(y.z, w)[h] * 100 for c, w in (("sc", "sv"), ("pc", "pv")))
        q = np.isfinite(da)
        i, z, junta, da, fs, fp = (x[q] for x in (i, z, junta, da, fs, fp))
        a, c = np.flatnonzero(junta), np.flatnonzero(~junta)
        gm = tramo_num(i)
        par = empareja(z[a], gm[a], z[c], gm[c], 0.25)
        ia, ic = a[par[:, 0]], c[par[:, 1]]
        celdas[f"T56-Q5|{s}"] = (i[ia], (da[ia] < 0).astype(float) - (da[ic] < 0))
        base = np.arange(1, y.n // 60) * 60
        dbase = (oi[base] / oi[base - 60] - 1) * 100
        m = np.isin(muestra(i[ia]), AMBAS)
        mb = np.isin(muestra(base), AMBAS) & np.isfinite(dbase)
        for nombre, x in (("oi_cae", (da < 0).astype(float)), ("cambio_oi_pct", da), ("spot_compra", np.where(np.isfinite(fs), fs > 0, np.nan)),
                          ("neto_spot_pct", fs), ("futuros_compran", np.where(np.isfinite(fp), fp > 0, np.nan)), ("neto_futuros_pct", fp),
                          ("oi_sube_y_spot_compra", np.where(np.isfinite(fs), (da > 0) & (fs > 0), np.nan))):
            r = boot_media((x[ia] - x[ic])[m], mes(i[ia][m]))
            tabla.append([s, nombre, int(junta.sum()), int((~junta).sum()), r["n"], float(np.nanmean(x[ia][m])), float(np.nanmean(x[ic][m])),
                          r["est"], r["lo"], r["hi"], float((dbase[mb] < 0).mean()) if nombre == "oi_cae" else np.nan])
    escribe(f"{SALIDA}/q56_5_sol.tsv", ["activo", "medida", "subidas_juntas", "subidas_solas", "pares", "juntas", "solas", "dif", "lo", "hi", "todas_las_horas"], tabla)
    return celdas


def main():
    partes = sys.argv[1:] or ["q1", "q2", "q3", "q4", "q5"]
    v = {}
    for s in SIMBOLOS:
        z = carga(s, "c", "h", "l", "oi", "pv", "pc", "sv", "sc")
        v[s] = Vista(z)
        v[s].lh, v[s].ll = np.log(z["h"]), np.log(z["l"])
    ny, ter = desfase_ny(), v["BTC"].tercil()
    celdas = {}
    for n, f in (("q1", lambda: q1(v, ny)), ("q2", lambda: q2(v, ter)), ("q3", q3), ("q4", lambda: q4(v, ter)), ("q5", lambda: q5(v))):
        if n in partes:
            celdas |= f()
            print(n, flush=True)
    pral = ("T56-Q1|ETH", "T56-Q2|ETH", "T56-Q3|ETH", "T56-Q4|BTC-ETH", "T56-Q5|SOL")
    a = {k: x for k, x in celdas.items() if k in pral}
    r = {k: x for k, x in celdas.items() if k not in pral}
    escribe(f"{SALIDA}/q56_familia{'' if len(partes) == 5 else '_parcial'}.tsv", CAB_FAMILIA,
            familia("Q56", a, purga=0) + familia("Q56-replica", r, purga=0))
    if len(partes) == 5:  # el encargo pide purga y la familia se midio sin ella: aqui, con un dia a cada lado del cambio de tramo
        escribe(f"{SALIDA}/q56_purga.tsv", CAB_FAMILIA, familia("Q56", a) + familia("Q56-replica", r))
    assert movil


if __name__ == "__main__":
    main()
