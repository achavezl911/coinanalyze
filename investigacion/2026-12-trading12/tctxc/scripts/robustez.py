"""R2-R5 del registro R-robustez.md: pruebas que solo pueden bajar o avisar de una cifra ya publicada, nunca subirla.

Escribe resultados/r_robustez.tsv y resultados/r_rodante.tsv. Todo es EXPLORATORIO.
"""
import datetime as dt

import numpy as np
from avisos import Vista, rafaga
from c_correl import corr, corr_filas, dif2, externas, filas_c4, pareja, precio_log
from eventos_lib import EV, controles, otros_en
from lib import (
    SALIDA,
    SIMBOLOS,
    N,
    boot_fun,
    boot_media,
    carga,
    dif_medias,
    escribe,
    idx,
    mes,
    muestra,
    ny_a_idx,
    precio_antes,
)
from q54 import Datos, recorre, ruptura

AMBAS = ("ajuste", "seleccion")
FILAS = []


def anota(prueba, activo, medida, n, ref, r):
    FILAS.append([prueba, activo, medida, n, ref, r["est"], r["lo"], r["hi"]])
    print(*FILAS[-1], sep=" | ", flush=True)


# ---------------------------------------------------------------- R2: niveles a la misma distancia
def distancias(d, t):
    """Lo que separa el precio en t del maximo y del minimo de 24 h, en sigmas de 60 min (dos numeros >= 0)."""
    if t - 1440 < 0 or np.isfinite(d.h[t - 1440:t]).mean() < 0.95:
        return None
    p, sig = precio_antes(d.c, t)[0], np.sqrt(d.var7[t] * 60)
    if not np.isfinite(p) or not np.isfinite(sig):
        return None
    return np.log(np.nanmax(d.h[t - 1440:t]) / p) / sig, np.log(p / np.nanmin(d.l[t - 1440:t])) / sig


def plantada(d, t, arriba, abajo):
    """Primera ruptura en [t, t + 60) de dos niveles puestos a esas distancias del precio: trampa (1), valida (0), ninguna (None)."""
    p, sig = precio_antes(d.c, t)[0], np.sqrt(d.var7[t] * 60)
    if t + 301 > N or not np.isfinite(p) or not np.isfinite(sig):
        return "sin dato"
    hi, lo = p * np.exp(arriba * sig), p * np.exp(-abajo * sig)
    c = d.c[t:t + 60]
    with np.errstate(invalid="ignore"):
        fuera = np.flatnonzero((c > hi) | (c < lo))
    if not fuera.size:
        return None
    j = t + int(fuera[0])
    fin = precio_antes(d.c, j + 241)[0]
    if not np.isfinite(fin):
        return "sin dato"
    return float(fin < hi if d.c[j] > hi else fin > lo)


def r2(datos):
    for s, d in datos.items():
        filas, ts, frec, tf, lejos = [], [], [], [], ([], [])
        for tipo in ("CPI", "NFP", "FOMC"):
            for t0 in EV[tipo]:
                if t0 + 301 > N or otros_en(t0, t0 + 300, t0) or muestra(t0) not in AMBAS:
                    continue
                q = distancias(d, t0)
                if q is None:
                    continue
                r = ruptura(d, t0)
                if r is not None:
                    filas.append((r[2], 1))
                    ts.append(t0)
                plant = []
                for x in controles(tipo, t0, 0, 300):
                    if muestra(x) not in AMBAS:
                        continue
                    k = plantada(d, x, *q)
                    if k == "sin dato":
                        continue
                    plant.append(k is not None)
                    if k is not None:
                        filas.append((k, 0))
                        ts.append(x)
                    g = distancias(d, x)
                    if g:
                        lejos[1].append(min(g))
                if plant:
                    frec.append(float(r is not None) - np.mean(plant))
                    tf.append(t0)
                    lejos[0].append(min(q))
        f, ts = np.array(filas, float), np.array(ts)
        ev = f[:, 1] > 0.5
        anota("R2 trampas, nivel a la misma distancia", s, "tasa en evento menos tasa plantada", int(ev.sum()), float(f[~ev, 0].mean()),
              boot_fun(f, mes(ts), dif_medias))
        anota("R2 rupturas, nivel a la misma distancia", s, "frecuencia en evento menos plantada", len(frec), int((~ev).sum()),
              boot_media(frec, mes(np.array(tf))))
        anota("R2 distancia al nivel mas cercano", s, "mediana en sigmas: evento (n) y control (referencia)", len(lejos[0]), float(np.median(lejos[1])),
              {"est": float(np.median(lejos[0])), "lo": np.nan, "hi": np.nan})


# ---------------------------------------------------------------- R3: rafaga y su pareja en la misma franja de 4 h
def r3(v, ter):
    b, y = v["BTC"], v["ETH"]
    es, vale = rafaga(b)
    n = es.size
    rb, re = b.r[:n * 60].reshape(-1, 60), y.r[:n * 60].reshape(-1, 60)
    z = np.arctanh(np.clip(corr_filas(rb, re, 55), -0.9999, 0.9999))
    rv, rve = (np.log(np.nansum(x**2, 1) + 1e-18) for x in (rb, re))
    g, franja = ter[np.arange(n) * 60], np.arange(n) % 24 // 4
    q = vale & np.isfinite(z) & (g >= 0) & (rv > -30) & np.isin(muestra(np.arange(n) * 60), AMBAS)
    c, libre, par = np.flatnonzero(q & ~es), np.ones(n, bool), []
    for k in np.random.default_rng(32052).permutation(np.flatnonzero(q & es)):
        w = c[np.searchsorted(c, k - 720):np.searchsorted(c, k + 721)]
        w = w[libre[w] & (g[w] == g[k]) & (franja[w] == franja[k]) & (np.abs(rv[w] - rv[k]) <= np.log(1.2))]
        if w.size:
            j = w[np.argmin(np.abs(rv[w] - rv[k]))]
            libre[j] = False
            par.append((k, j))
    p = np.array(par)
    m = muestra(p[:, 0] * 60)
    for tramo in AMBAS:
        w = m == tramo
        anota("R3 rafaga menos pareja en la misma franja de 4 h", "BTC-ETH", f"z de Fisher, {tramo}", int(w.sum()), np.nan,
              boot_media((z[p[:, 0]] - z[p[:, 1]])[w], mes(p[w, 0] * 60)))
    for nombre, x in (("BTC", rv), ("ETH", rve)):
        anota("R3 varianza que queda sin igualar", nombre, "ln(varianza rafaga / varianza pareja)", len(p), np.nan,
              boot_media(x[p[:, 0]] - x[p[:, 1]], mes(p[:, 0] * 60)))


# ---------------------------------------------------------------- R4: dolar y Nasdaq
def r4(v):
    ex, c = externas(), v["BTC"].c
    x = filas_c4(c, ex)
    x = x[np.isfinite(x[:, :5]).all(1)]
    for signo, nombre in ((-1, "Nasdaq baja"), (1, "Nasdaq sube")):
        q = np.sign(x[:, 1]) == signo
        f = np.stack([x[q, 3] * 1e4, (x[q, 2] < 0).astype(float)], 1)
        anota(f"R4a {nombre}: BTC con dolar bajando menos dolar subiendo, mismo dia (pb)", "BTC", "diferencia de medias", len(f), int(f[:, 1].sum()),
              boot_fun(f, np.flatnonzero(q) // 20, dif2))
    sem = {}
    for d, val in sorted(ex["usd_broad"].items()):
        sem[d - dt.timedelta(days=d.weekday())] = (d, val)
    k = sorted(sem)

    def sabido(d, dias):
        return idx((d + dt.timedelta(days=7 - d.weekday() + dias)).isoformat() + "T00:00")

    x = filas_c4(c, ex)
    for dias, nombre in ((1, "martes (publicado)"), (2, "miercoles")):
        w = np.array([(sabido(sem[b][0], dias), np.log(sem[b][1] / sem[a][1])) for a, b in zip(k[:-1], k[1:], strict=True)])
        f = np.array([(precio_log(c, int(i) + 10080) - precio_log(c, int(i)), r) for i, r in w])
        f = f[np.isfinite(f).all(1)]
        anota("R4b BTC 7 dias despues contra el dolar publicado", "BTC", f"correlacion, conocido el {nombre}", len(f), np.nan,
              boot_fun(f, np.arange(len(f)) // 4, corr))
        ult = np.searchsorted(w[:, 0], x[:, 6], side="right") - 1
        pub = np.where(ult >= 0, w[np.maximum(ult, 0), 1], np.nan)
        f = np.stack([x[:, 5] * 1e4, np.where(np.isfinite(pub), (x[:, 1] < 0) & (pub < 0), np.nan)], 1)
        f = f[np.isfinite(f).all(1)]
        anota("R4b BTC 24 h despues con los dos bajando menos resto (pb)", "BTC", f"diferencia, conocido el {nombre}", len(f), int(f[:, 1].sum()),
              boot_fun(f, np.arange(len(f)) // 20, dif2))


def rodante(v, w=60):
    """R4c: correlacion de w dias de mercado, un valor por dia, conocida al cierre del ultimo."""
    ex, c, filas = externas(), v["BTC"].c, []
    series = {}
    for serie, hora in (("nasdaq", 16), ("sp500", 16), ("vix", 16), ("usd_broad", 12)):
        series[serie] = np.array([(b.toordinal(), precio_log(c, ny_a_idx(b, hora, 0)) - precio_log(c, ny_a_idx(a, hora, 0)), r)
                                  for a, b, r in pareja(ex, serie)])
    dias = np.arange(1, v["BTC"].n // 1440 + 1) * 1440
    pb, pe = (np.log(precio_antes(v[s].c, dias)) for s in ("BTC", "ETH"))
    dia0 = dt.date(2020, 1, 1).toordinal()
    e = np.stack([dias[1:] / 1440 + dia0 - 1, np.diff(pb), np.diff(pe - pb)], 1)
    series["ETH/BTC (todos los dias desde 2020)"] = e
    series["ETH/BTC (desde 2024-10-15)"] = e[e[:, 0] >= dt.date(2024, 10, 15).toordinal()]
    for nombre, f in series.items():
        f = f[np.isfinite(f).all(1)]
        r = np.array([np.corrcoef(f[k - w:k, 1], f[k - w:k, 2])[0, 1] for k in range(w, len(f) + 1)])
        total = corr(f[:, 1:])
        j, m = int(r.argmin()), int(r.argmax())
        filas.append([nombre, len(f), len(r), len(f) // w, total, float(r.min()), dt.date.fromordinal(int(f[j + w - 1, 0])).isoformat(),
                      float(np.quantile(r, 0.1)), float(np.median(r)), float(np.quantile(r, 0.9)), float(r.max()),
                      dt.date.fromordinal(int(f[m + w - 1, 0])).isoformat(), float(np.mean(r * total < 0)), float(r[-1])])
    escribe(f"{SALIDA}/r_rodante.tsv", ["serie_contra_btc", "dias", "ventanas_de_60", "ventanas_sin_solape", "corr_total", "minimo", "acaba", "p10", "mediana",
            "p90", "maximo", "acaba_max", "parte_con_signo_contrario", "ultima"], filas)
    for f in filas:
        print(*f, sep=" | ", flush=True)


# ---------------------------------------------------------------- R5: cada fecha de control, una sola vez
def r5(datos):
    for s, d in datos.items():
        ev, ct = set(), set()
        for t0 in EV["CPI"]:
            if t0 + 1440 <= N and not otros_en(t0 - 60, t0 + 1440, t0):
                ev.add(int(t0))
                ct |= {int(x) for x in controles("CPI", t0, -60, 1440)}
        filas, ts = [], []
        for t, es in [(t, 1) for t in sorted(ev)] + [(t, 0) for t in sorted(ct - ev)]:
            if muestra(t) not in AMBAS:
                continue
            for h in (24, 18, 12, 6):
                if t - 60 * h < 0:
                    continue
                sig = np.sqrt(d.var7[t - 60 * h] * 1440)
                for lado in (1, -1):
                    r = recorre(d, t, h, lado, sig)
                    if r is not None and np.isfinite(r[0]):
                        filas.append((float(r[2] == "stop" and r[1] <= t + 60), es))
                        ts.append(t)
        f, ts = np.array(filas, float), np.array(ts)
        q = f[:, 1] > 0.5
        anota("R5 stop tocado en +-60 min de CPI, control sin repetir", s, "diferencia", int(q.sum()), float(f[~q, 0].mean()), boot_fun(f, mes(ts), dif_medias))
        anota("R5 fechas de control distintas en Q2", s, "fechas", len({int(t) for t in ts[~q]}), np.nan,
              {"est": float(f[q, 0].mean()), "lo": np.nan, "hi": np.nan})
        ev, ct = set(), set()
        for tipo in ("CPI", "NFP", "FOMC"):
            for t0 in EV[tipo]:
                if t0 + 301 <= N and not otros_en(t0, t0 + 300, t0):
                    ev.add(int(t0))
                    ct |= {int(x) for x in controles(tipo, t0, 0, 300)}
        filas, ts, hay = [], [], {0: 0, 1: 0}
        for t, es in [(t, 1) for t in sorted(ev)] + [(t, 0) for t in sorted(ct - ev)]:
            if muestra(t) not in AMBAS:
                continue
            hay[es] += 1
            r = ruptura(d, t)
            if r is not None:
                filas.append((r[2], es))
                ts.append(t)
        f, ts = np.array(filas, float), np.array(ts)
        q = f[:, 1] > 0.5
        anota("R5 trampas, control sin repetir", s, "diferencia", int(q.sum()), float(f[~q, 0].mean()), boot_fun(f, mes(ts), dif_medias))
        anota("R5 frecuencia de ruptura, control sin repetir", s, "evento; referencia = control", hay[1], float((~q).sum() / hay[0]),
              {"est": float(q.sum() / hay[1]), "lo": np.nan, "hi": np.nan})


def main():
    np.seterr(invalid="ignore", divide="ignore")
    datos = {s: Datos(s) for s in SIMBOLOS}
    r2(datos)
    r5(datos)
    del datos
    v = {s: Vista(carga(s, "c", "pv") if s == "BTC" else carga(s, "c")) for s in ("BTC", "ETH")}
    r3(v, v["BTC"].tercil())
    r4(v)
    rodante(v)
    escribe(f"{SALIDA}/r_robustez.tsv", ["prueba", "activo", "medida", "n", "referencia", "est", "lo", "hi"], FILAS)


if __name__ == "__main__":
    main()
