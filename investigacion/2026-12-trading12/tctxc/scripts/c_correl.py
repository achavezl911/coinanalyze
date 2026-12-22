"""C1-C4: correlacion rodante, adelanto entre activos, si se puede cobrar, y lo externo diario (T34b)."""
import csv
import datetime as dt
import os
import sys

import numpy as np
from avisos import Vista, beta7, salto_btc, salto_propio
from eventos_lib import funding_entre, pagos_funding
from lib import (
    CAB_FAMILIA,
    COSTE_PB,
    DATOS,
    ESTRES_PB,
    INSUMOS,
    MUESTRAS,
    REPLICAS,
    SALIDA,
    SEMILLA,
    SIMBOLOS,
    T0,
    boot_fun,
    boot_media,
    carga,
    escribe,
    familia,
    holm,
    idx,
    mes,
    muestra,
    ny_a_idx,
    precio_antes,
)
from segundos import MESES

PARES = (("BTC", "ETH"), ("BTC", "SOL"), ("ETH", "SOL"))


def corr_filas(x, y, minimo):
    """Correlacion de Pearson fila a fila con los pares que existen; NaN si hay menos de `minimo`."""
    q = np.isfinite(x) & np.isfinite(y)
    n = q.sum(1)
    a, b = np.where(q, x, 0.0), np.where(q, y, 0.0)
    with np.errstate(invalid="ignore", divide="ignore"):
        ma, mb = a.sum(1) / n, b.sum(1) / n
        cab = (a * b).sum(1) / n - ma * mb
        va, vb = (a * a).sum(1) / n - ma**2, (b * b).sum(1) / n - mb**2
        return np.where(n >= minimo, cab / np.sqrt(va * vb), np.nan)


def c1(v):
    celdas, tabla, errores = {}, [], []
    ter = v["BTC"].tercil()[::1440]
    for a, b in PARES:
        ra, rb = (v[s].r5.reshape(-1, 288) for s in (a, b))
        co = corr_filas(ra, rb, 270)
        z = np.arctanh(co)
        t, dif, err = [], [], []
        for d in range(90, z.size - 7, 7):
            fut, p30, todo = z[d:d + 7], z[d - 30:d], z[:d]
            if np.isfinite(fut).sum() < 6 or np.isfinite(p30).sum() < 25 or np.isfinite(todo).sum() < 90:
                continue
            m = np.nanmean(fut)
            m30, m0 = np.nanmean(p30), np.nanmean(todo)
            t.append(d * 1440)
            dif.append(abs(m - m30) - abs(m - m0))
            err.append((abs(m - m30), abs(m - m0), abs(np.tanh(m) - np.tanh(m30)), abs(np.tanh(m) - np.tanh(m0))))
        celdas[f"C1|{a}-{b}"] = (np.array(t), np.array(dif))
        t, dif, err = np.array(t), np.array(dif), np.array(err)
        tramo = muestra(t)
        grupos = [(k, tramo == k) for k in MUESTRAS] + [("ajuste y seleccion", np.isin(tramo, ("ajuste", "seleccion")))]
        for g, q in [*grupos, ("ajuste, purga de 7 dias", muestra(t, 7 * 1440) == "ajuste")]:
            m = boot_media(dif[q], mes(t[q]))
            errores.append([f"{a}-{b}", g, m["n"], round(m["n_ef"], 1), *(float(x) for x in err[q].mean(0)), m["est"], m["lo"], m["hi"]])
        dias = np.arange(z.size)
        anio = (T0 + dias * np.timedelta64(1440, "m")).astype("datetime64[Y]").astype(int) + 1970
        with np.errstate(invalid="ignore"):
            beta = np.where(np.isfinite(z), np.nansum(ra * rb, 1) / np.nansum(ra * ra, 1), np.nan)
        grupos = [(f"ano {y}", anio == y) for y in range(2020, 2027)] + [(("calma", "medio", "movido")[k], ter[:z.size] == k) for k in range(3)]
        grupos += [("lunes a viernes", (dias + 2) % 7 < 5), ("fin de semana", (dias + 2) % 7 >= 5)]
        for g, q in grupos:
            m = boot_media(z[q], mes(dias[q] * 1440))
            if m["n"]:
                tabla.append([f"{a}-{b}", g, m["n"], round(m["n_ef"], 1), *(float(np.tanh(m[k])) for k in ("est", "lo", "hi")),
                              float(np.nanquantile(co[q], 0.05)), float(np.nanmedian(beta[q]))])
    escribe(f"{SALIDA}/c1_correlacion.tsv", ["par", "grupo", "dias", "n_ef", "corr", "lo", "hi", "corr_p5_diaria", "beta_mediana"], tabla)
    escribe(f"{SALIDA}/c1_familia.tsv", CAB_FAMILIA, familia("C1", celdas))
    escribe(f"{SALIDA}/c1_error.tsv", ["par", "tramo", "semanas", "n_ef", "error_30d_z", "error_historia_z", "error_30d_corr", "error_historia_corr",
            "dif_z", "lo", "hi"], errores)
    return celdas


def etbtc(v):
    """Descriptivo de T34b: ETH/BTC contra BTC con cierres diarios UTC."""
    filas = []
    dias = np.arange(1, v["BTC"].n // 1440 + 1) * 1440
    pb, pe = (np.log(precio_antes(v[s].c, dias)) for s in ("BTC", "ETH"))
    rb, re = np.diff(pb), np.diff(pe - pb)
    anio = (T0 + dias[1:] * np.timedelta64(1, "m")).astype("datetime64[Y]").astype(int) + 1970
    for y in range(2020, 2027):
        q = (anio == y) & np.isfinite(rb) & np.isfinite(re)
        x = np.stack([rb[q], re[q]], 1)
        m = boot_fun(x, np.arange(len(x)) // 20, lambda f: np.corrcoef(f.T)[0, 1])
        filas.append([y, m["n"], m["est"], m["lo"], m["hi"]])
    escribe(f"{SALIDA}/c4_ethbtc.tsv", ["ano", "dias", "corr_ethbtc_con_btc", "lo", "hi"], filas)


def agrega(v, w):
    """Rendimientos de w minutos por dia: matriz (dias, 1440 / w)."""
    i = np.arange(v.n // w + 1) * w
    p = np.full(i.size, np.nan)
    p[1:] = np.log(precio_antes(v.c, i[1:], min(w, 5)))
    r = np.diff(p)
    return r[:r.size // (1440 // w) * (1440 // w)].reshape(-1, 1440 // w)


def asimetria(x, y, minimo):
    return corr_filas(x[:, :-1], y[:, 1:], minimo) - corr_filas(y[:, :-1], x[:, 1:], minimo)


def baraja(x, y, bloque, minimo, veces=100):
    """Control: cada dia de x con otro dia de y del mismo mes."""
    rng = np.random.default_rng(SEMILLA)
    out = []
    for _ in range(veces):
        perm = np.arange(len(x))
        for m in np.unique(bloque):
            j = np.flatnonzero(bloque == m)
            perm[j] = np.roll(j, rng.integers(1, max(j.size, 2)))
        out.append(np.nanmean(asimetria(x, y[perm], minimo)))
    return float(np.mean(out)), float(np.quantile(out, 0.025)), float(np.quantile(out, 0.975))


def baraja_segundos(por_mes, veces=100):
    """El mismo control a 1 s: por_mes = [(dias del mes, media de A con cada giro posible)]; cada baraja sortea un giro por mes."""
    rng = np.random.default_rng(SEMILLA)
    n = np.array([d for d, _ in por_mes], float)
    out = [np.average([g[rng.integers(0, g.size)] for _, g in por_mes], weights=n) for _ in range(veces)]
    return float(np.mean(out)), float(np.quantile(out, 0.025)), float(np.quantile(out, 0.975))


def segundos_mes(mm, serie):
    ruta = f"{DATOS}/s1_{serie}_{mm}.npz"
    if not os.path.exists(ruta):
        return None
    with np.load(ruta) as z:
        return {k: z[k] for k in z.files}


def lleno(p, tope=60):
    """Ultimo precio conocido por segundo; pasados `tope` segundos sin operaciones es un hueco (NaN), no un precio quieto."""
    j = np.where(np.isfinite(p), np.arange(p.size), -1)
    j = np.maximum.accumulate(j)
    return np.where((j >= 0) & (np.arange(p.size) - j <= tope), p[np.maximum(j, 0)], np.nan).astype(np.float64)


def c2(v):
    celdas, control, curva, reg = {}, [], [], []
    ter = v["BTC"].tercil()[::1440]
    for x, y in PARES:
        for w in (1, 5, 15, 60):
            a, b = agrega(v[x], w), agrega(v[y], w)
            if w == 60:  # por mes: 24 datos al dia no dan para una correlacion diaria
                m = mes(np.arange(len(a)) * 1440)
                u = np.unique(m)
                largo = 744
                aa, bb = np.full((u.size, largo), np.nan), np.full((u.size, largo), np.nan)
                for k, uu in enumerate(u):
                    q = m == uu
                    aa[k, :q.sum() * 24], bb[k, :q.sum() * 24] = a[q].ravel(), b[q].ravel()
                t = np.array([np.flatnonzero(m == uu)[0] * 1440 + 20160 for uu in u])
                d, minimo, a, b, blo = asimetria(aa, bb, 500), 500, aa, bb, u // 3
            else:
                minimo = int(0.9 * 1440 / w) - 2
                d, t = asimetria(a, b, minimo), np.arange(len(a)) * 1440 + 720
                blo = mes(t)
            celdas[f"C2|{x}->{y}|{w}m"] = (t, d)
            q = np.isfinite(d) & (muestra(t) == "ajuste")
            control.append([f"{x}->{y}", f"{w}m", int(q.sum()), float(d[q].mean()), *baraja(a[q], b[q], blo[q], minimo)])
            if w in (1, 5):
                for k in range(-5, 6):
                    e = corr_filas(a[:, max(0, -k):a.shape[1] - max(0, k)], b[:, max(0, k):b.shape[1] - max(0, -k)], minimo - 10)
                    q = np.isin(muestra(t), ("ajuste", "seleccion"))
                    curva.append([f"{x}->{y}", f"{w}m", k, float(np.nanmean(e[q]))])
            if w == 1:
                anio = (T0 + t * np.timedelta64(1, "m")).astype("datetime64[Y]").astype(int) + 1970
                grupos = [(str(k), anio == k) for k in range(2020, 2027)]
                grupos += [(n, ter[:d.size] == k) for k, n in enumerate(("calma", "medio", "movido"))]
                grupos += [("fin de semana", (np.arange(d.size) + 2) % 7 >= 5)]
                sin_usado = np.isin(muestra(t, 0), ("ajuste", "seleccion"))
                for g, q in grupos:  # el tramo ya usado no se mira: ningun adelanto paso ajuste y seleccion
                    q = q & sin_usado
                    e = boot_media(d[q], mes(t[q]))
                    if e["n"] >= 30:
                        reg.append([f"{x}->{y}", "1m", g, e["n"], e["est"], e["lo"], e["hi"]])
    seg = {p: ([], []) for p in PARES}
    acum, giros = {}, {}
    for mm in [m for tramo in MESES.values() for m in tramo]:
        z = {s: segundos_mes(mm, f"futuros_{s}") for s in SIMBOLOS}
        if any(q is None for q in z.values()):
            continue
        r = {}
        for s in SIMBOLOS:
            p = np.log(lleno(z[s]["p"]))
            r[s] = np.diff(p, prepend=np.nan)
            r[s] = r[s][:r[s].size // 86400 * 86400].reshape(-1, 86400)
        t = idx(mm + "-01T00:00") + np.arange(len(r["BTC"])) * 1440 + 720
        for x, y in PARES:
            seg[(x, y)][0].append(t)
            seg[(x, y)][1].append(asimetria(r[x], r[y], 80000))
            if mm not in MESES["usado"]:
                e = boot_media(seg[(x, y)][1][-1], np.arange(len(t)))  # un mes: bloques de dia
                reg.append([f"{x}->{y}", "1s", mm, e["n"], e["est"], e["lo"], e["hi"]])
            if mm in MESES["ajuste"]:
                g = [float(np.nanmean(asimetria(r[x], np.roll(r[y], k, axis=0), 80000))) for k in range(1, len(t))]
                giros.setdefault((x, y), []).append((int(np.isfinite(seg[(x, y)][1][-1]).sum()), np.array(g)))
            for k in (-30, -10, -5, -3, -2, -1, 0, 1, 2, 3, 5, 10, 30):
                e = corr_filas(r[x][:, max(0, -k):86400 - max(0, k)], r[y][:, max(0, k):86400 - max(0, -k)], 80000)
                acum.setdefault((x, y, k), []).append((mm, float(np.nanmean(e))))
        print(mm, flush=True)
    for (x, y), (t, d) in seg.items():
        if t:
            celdas[f"C2|{x}->{y}|1s"] = (np.concatenate(t), np.concatenate(d))
    for (x, y, k), e in acum.items():
        for tramo in ("ajuste", "seleccion"):
            q = [b for a, b in e if a in MESES[tramo]]
            if q:
                curva.append([f"{x}->{y}", f"1s {tramo}", k, float(np.mean(q))])
    for (x, y), g in giros.items():
        t, d = celdas[f"C2|{x}->{y}|1s"]
        q = np.isfinite(d) & (muestra(t, 0) == "ajuste")
        control.append([f"{x}->{y}", "1s", int(q.sum()), float(d[q].mean()), *baraja_segundos(g)])
    escribe(f"{SALIDA}/c2_familia.tsv", CAB_FAMILIA, familia("C2", celdas, purga=0))
    escribe(f"{SALIDA}/c2_control_barajado.tsv", ["par", "escala", "dias", "asimetria", "barajado_media", "barajado_lo", "barajado_hi"], control)
    escribe(f"{SALIDA}/c2_curva.tsv", ["par", "escala", "desfase", "corr_media"], curva)
    escribe(f"{SALIDA}/c2_regimen.tsv", ["par", "escala", "grupo", "dias", "asimetria", "lo", "hi"], reg)


def c3(v):
    celdas, neto, ctrl = {}, {}, {}
    for s in ("ETH", "SOL"):
        pagos = pagos_funding(s)
        i, lado, _ = salto_btc(v["BTC"], v[s])
        j, ladoj = salto_propio(v["BTC"], v[s])
        for h in (1, 5, 15, 60):
            def pb(i, lado, s=s, h=h):
                return lado * np.log(precio_antes(v[s].c, i + h) / precio_antes(v[s].c, i, 1)) * 1e4
            g = pb(i, lado)
            k = f"C3|{s}|{h}m"
            celdas[k] = (i, g)
            neto[k] = g - COSTE_PB - lado * funding_entre(pagos, i, i + h) * 1e4
            ctrl[k] = (j, pb(j, ladoj))
    filas = []
    for fila in familia("C3", celdas):
        k = fila[1]
        i = celdas[k][0]
        m = muestra(i)
        n = [boot_media(neto[k][m == t], mes(i[m == t])) for t in ("ajuste", "seleccion")]
        j, gj = ctrl[k]
        q = muestra(j) == "ajuste"
        c = boot_media(gj[q], mes(j[q]))
        ok = fila[9] < 0.05 and n[0]["lo"] > 0 and n[1]["lo"] > 0
        filas.append(fila[:15] + [n[0]["est"], n[0]["lo"], n[0]["hi"], n[1]["est"], n[1]["lo"], n[1]["hi"], n[0]["est"] - ESTRES_PB,
                                  c["n"], c["est"], c["lo"], c["hi"], "CANDIDATA" if ok else "RUIDO (no paga)"])
    escribe(f"{SALIDA}/c3_cobrar.tsv", CAB_FAMILIA[:15] + ["neto_aj", "neto_lo_aj", "neto_hi_aj", "neto_se", "neto_lo_se", "neto_hi_se",
            "neto_estres_aj", "n_control", "control_bruto", "control_lo", "control_hi", "clase"], filas)
    filas = []
    for s in ("ETH", "SOL"):  # con retraso, en segundos: descriptivo
        i, lado, _ = salto_btc(v["BTC"], v[s])
        for tramo in ("ajuste", "seleccion"):
            reg = {}
            for mm in MESES[tramo]:
                z = segundos_mes(mm, f"futuros_{s}")
                if z is None:
                    continue
                p, t0 = np.log(lleno(z["p"])), idx(mm + "-01T00:00")
                q = (i >= t0) & (i + 61 < t0 + p.size // 60)
                k = (i[q] - t0) * 60
                for lat in (0, 1, 5, 30):
                    for h in (60, 300, 900, 3600):
                        reg.setdefault((lat, h), []).append(np.stack([i[q], lado[q] * (p[k + h - 1] - p[k + lat - 1]) * 1e4], 1))
            for (lat, h), x in reg.items():
                x = np.concatenate(x)
                m = boot_media(x[:, 1], x[:, 0].astype(int) // 1440)
                filas.append([s, tramo, lat, h, m["n"], m["est"], m["lo"], m["hi"], m["est"] - COSTE_PB])
    escribe(f"{SALIDA}/c3_retraso.tsv", ["activo", "tramo", "retraso_s", "salida_s", "n", "bruto_pb", "lo", "hi", "neto_pb"], filas)


# ---------------------------------------------------------------- T34b
def externas():
    out = {}
    with open(f"{INSUMOS}/external_macro_observation.psv", encoding="utf-8") as f:
        for fila in csv.reader(f, delimiter="|"):
            out.setdefault(fila[0], {})[dt.date.fromisoformat(fila[1])] = float(fila[2])
    return out


def pareja(ex, serie, nivel=False):
    """Cambio entre observaciones seguidas: [(dia anterior, dia, cambio)]. Rendimiento log, o diferencia si es un tipo."""
    d = sorted(ex[serie].items())
    return [(a, b, (y - x) if nivel else np.log(y / x)) for (a, x), (b, y) in zip(d[:-1], d[1:], strict=True)]


def martes_despues(d):
    """Martes 00:00 UTC de la semana siguiente: cuando se da por conocido el dolar amplio del dia d."""
    lunes = d + dt.timedelta(days=7 - d.weekday())
    return idx((lunes + dt.timedelta(days=1)).isoformat() + "T00:00")


def reg2(f):
    """Coeficientes tipificados de y contra (x1, x2); devuelve el de x2."""
    z = (f - f.mean(0)) / f.std(0)
    return np.linalg.lstsq(z[:, 1:], z[:, 0], rcond=None)[0][1]


def corr(f):
    return np.corrcoef(f[:, 0], f[:, 1])[0, 1]


def dif2(f):
    q = f[:, 1] > 0.5
    return f[q, 0].mean() - f[~q, 0].mean() if q.any() and not q.all() else np.nan


def precio_log(c, i):
    return float(np.log(precio_antes(c, i)[0])) if 5 < i <= c.size else np.nan


def filas_c4(c, ex):
    """Una fila por dia: (dia, Nasdaq, dolar, BTC de cierre a cierre, BTC de mediodia a mediodia, BTC 24 h despues, 00:00 UTC de d + 1)."""
    def lp(i):
        return precio_log(c, i)

    nq = {b: (a, r) for a, b, r in pareja(ex, "nasdaq")}
    us = {b: (a, r) for a, b, r in pareja(ex, "usd_broad")}
    filas = []
    for d in sorted(set(nq) & set(us)):
        (a, rn), (e, ru) = nq[d], us[d]
        cierre = lp(ny_a_idx(d, 16, 0)) - lp(ny_a_idx(a, 16, 0))
        medio = lp(ny_a_idx(d, 12, 0)) - lp(ny_a_idx(e, 12, 0))
        man = idx((d + dt.timedelta(days=1)).isoformat() + "T00:00")
        sig = lp(man + 1440) - lp(man)
        filas.append((d.toordinal(), rn, ru, cierre, medio, sig, man))
    return np.array(filas)


def c4(v):
    ex = externas()
    c = v["BTC"].c
    x = filas_c4(c, ex)

    def lp(i):
        return precio_log(c, i)

    # semana del dolar: cambio entre el ultimo valor de cada semana y el de la anterior, conocido el martes siguiente
    sem = {}
    for d, val in sorted(ex["usd_broad"].items()):
        sem[d - dt.timedelta(days=d.weekday())] = (d, val)
    k = sorted(sem)
    w = [(martes_despues(sem[b][0]), np.log(sem[b][1] / sem[a][1])) for a, b in zip(k[:-1], k[1:], strict=True)]
    w = np.array([(i, r, lp(int(i) + 10080) - lp(int(i))) for i, r in w])
    ult = np.searchsorted(w[:, 0], x[:, 6], side="right") - 1
    ru_pub = np.where(ult >= 0, w[np.maximum(ult, 0), 1], np.nan)
    bajan = ((x[:, 1] < 0) & (x[:, 2] < 0)).astype(float)
    bajan_pub = np.where(np.isfinite(ru_pub), (x[:, 1] < 0) & (ru_pub < 0), np.nan)
    pruebas = {"C4a corr(BTC, Nasdaq) mismo dia": (x[:, [3, 1]], corr), "C4b corr(BTC, dolar) mismo dia": (x[:, [4, 2]], corr),
               "C4c BTC con los dos bajando menos resto, mismo dia (pb)": (np.stack([x[:, 3] * 1e4, bajan], 1), dif2),
               "C4de coef. dolar con Nasdaq delante, mismo dia": (x[:, [3, 1, 2]], reg2),
               "C4f corr(BTC 24 h despues, Nasdaq)": (x[:, [5, 1]], corr),
               "C4g corr(BTC 7 dias despues, dolar publicado)": (w[:, [2, 1]], corr),
               "C4h BTC 24 h despues con los dos bajando (publicado) menos resto (pb)": (np.stack([x[:, 5] * 1e4, bajan_pub], 1), dif2)}
    res, rng = [], np.random.default_rng(SEMILLA)
    for nombre, (f, fun) in pruebas.items():
        f = f[np.isfinite(f).all(1)]
        largo = 4 if "7 dias" in nombre else 20
        b = np.arange(len(f)) // largo
        m = boot_fun(f, b, fun, REPLICAS)
        partes = [float(fun(q)) for q in np.array_split(f, 4)]
        nulo = []
        for _ in range(2000):  # control: los bloques de lo externo barajados frente a BTC
            o = np.concatenate([np.flatnonzero(b == j) for j in rng.permutation(b.max() + 1)])
            g = f.copy()
            g[:, 1:] = f[o, 1:]
            nulo.append(fun(g))
        pb = (1 + np.sum(np.abs(np.array(nulo)) >= abs(m["est"]))) / 2001
        ef = m["n"] * (1 - 0) if fun is not dif2 else int(min(f[:, 1].sum(), (1 - f[:, 1]).sum()))
        res.append([nombre, m["n"], ef, m["bloques"], m["est"], m["lo"], m["hi"], m["p"], float(pb), *partes])
    h = holm([r[7] for r in res])
    for r, p in zip(res, h, strict=True):
        mismo = all(q * r[4] > 0 for q in r[9:])
        pred = "despues" in r[0]
        r.insert(8, float(p))
        r.append("DESCRIPTOR" if p < 0.05 and mismo and not pred else ("posible, SIN CALIBRAR" if p < 0.05 and mismo else "RUIDO"))
    escribe(f"{SALIDA}/c4_externo.tsv", ["prueba", "n", "casos_celda_menor_o_n", "bloques", "est", "lo", "hi", "p", "p_holm", "p_barajado",
            "tramo1", "tramo2", "tramo3", "tramo4", "clase"], res)
    tabla = []
    for a, na in ((-1, "Nasdaq baja"), (1, "Nasdaq sube")):
        for b, nb in ((-1, "dolar baja"), (1, "dolar sube")):
            q = (np.sign(x[:, 1]) == a) & (np.sign(x[:, 2]) == b)
            for col, nombre in ((3, "mismo dia"), (5, "24 h despues")):
                y = x[q, col] * 1e4
                y = y[np.isfinite(y)]
                m = boot_media(y, np.flatnonzero(q)[:y.size] // 20)
                tabla.append([na, nb, nombre, y.size, m["est"], m["lo"], m["hi"], float((y < 0).mean())])
    escribe(f"{SALIDA}/c4_tabla2x2.tsv", ["nasdaq", "dolar", "ventana", "dias", "btc_medio_pb", "lo", "hi", "fraccion_btc_baja"], tabla)
    print("corr Nasdaq-dolar", np.corrcoef(x[:, 1], x[:, 2])[0, 1], "dias", len(x), dt.date.fromordinal(int(x[0, 0])), dt.date.fromordinal(int(x[-1, 0])))
    otros = []
    for serie in ("sp500", "vix", "treasury_2y", "real_yield_10y", "stablecoin_supply_usd", "nasdaq", "usd_broad"):
        for nombre_s in SIMBOLOS:
            cs = v[nombre_s].c
            hora = 12 if serie == "usd_broad" else 16
            f = []
            for a, b, r in pareja(ex, serie, nivel=serie in ("treasury_2y", "real_yield_10y")):
                ia, ib = ny_a_idx(a, hora, 0), ny_a_idx(b, hora, 0)
                if serie == "stablecoin_supply_usd":
                    ia, ib = idx(a.isoformat() + "T00:00"), idx(b.isoformat() + "T00:00")
                if ib <= cs.size:
                    f.append((np.log(precio_antes(cs, ib)[0] / precio_antes(cs, ia)[0]), r))
            f = np.array(f)
            f = f[np.isfinite(f).all(1)]
            m = boot_fun(f, np.arange(len(f)) // 20, corr)
            otros.append([nombre_s, serie, m["n"], m["est"], m["lo"], m["hi"], *(float(corr(q)) for q in np.array_split(f, 4)), "descriptivo"])
    escribe(f"{SALIDA}/c4_otras.tsv", ["activo", "serie", "n", "corr_mismo_dia", "lo", "hi", "tramo1", "tramo2", "tramo3", "tramo4", "nota"], otros)


def main():
    v = {s: Vista(carga(s, "c")) for s in SIMBOLOS}
    partes = sys.argv[1:] or ["c1", "c2", "c3", "c4"]
    if "c1" in partes:
        c1(v)
        etbtc(v)
    if "c4" in partes:
        c4(v)
    if "c3" in partes:
        c3(v)
    if "c2" in partes:
        c2(v)
    assert set(MUESTRAS) == {"ajuste", "seleccion", "usado"} and beta7


if __name__ == "__main__":
    main()
