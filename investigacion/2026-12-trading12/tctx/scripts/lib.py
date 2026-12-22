"""Piezas comunes: reloj, muestras, volatilidad, remuestreo por bloques, Holm y coste.

Convencion unica: el indice i es el minuto [T0 + i, T0 + i + 1). Un precio de cierre c[i] se conoce en i + 1.
"""
import datetime as dt
import os
from zoneinfo import ZoneInfo

import numpy as np

DATOS = os.environ.get("TCTX_DATOS", "/datos/investigacion/trading12/tctx")
SIMBOLOS = ("BTC", "ETH", "SOL")
T0 = np.datetime64("2020-01-01T00:00", "m")
T0_MS = 1577836800000
FIN_USADO = 2541 * 1440  # hasta 2026-12-16T00:00Z, excluido: aqui acaba lo medido en este estudio
N = int(os.environ.get("TCTX_DIAS", 2541)) * 1440  # largo de la rejilla; solo cambia para la confirmacion con datos futuros
NY = ZoneInfo("America/New_York")
SEMILLA = 32052
REPLICAS = 10_000
COSTE_PB = 11.0 + 1.0 + 0.5  # comision ida y vuelta, diferencial y deslizamiento supuestos (los mismos de T46)
ESTRES_PB = 2.0


def idx(iso):
    """Minuto (UTC) -> indice de la rejilla."""
    return int((np.datetime64(iso.replace("Z", ""), "m") - T0).astype(int))


def iso(i):
    return str(T0 + np.timedelta64(int(i), "m")) + "Z"


MUESTRAS = {"ajuste": (0, idx("2024-01-01T00:00")), "seleccion": (idx("2024-01-01T00:00"), idx("2025-07-01T00:00")),
            "usado": (idx("2025-07-01T00:00"), FIN_USADO)}


def muestra(i, purga=1440):
    """Etiqueta de muestra por instante; vacia si [i - purga, i + purga) cruza un cambio de tramo."""
    i = np.asarray(i)
    out = np.full(i.shape, "", dtype="U9")
    for k, (a, b) in MUESTRAS.items():
        out[(i >= a + (purga if a else 0)) & (i < b - purga)] = k
    return out


def carga(s, *cols, hasta=N):
    with np.load(f"{DATOS}/m1_{s}.npz") as z:
        return {c: z[c][:hasta] for c in cols}


# ---------------------------------------------------------------- reloj de Nueva York
def ny_a_idx(fecha, hh, mm):
    """Hora local de Nueva York de una fecha -> indice UTC."""
    t = dt.datetime(fecha.year, fecha.month, fecha.day, hh, mm, tzinfo=NY).astimezone(dt.UTC)
    return int((np.datetime64(t.replace(tzinfo=None), "m") - T0).astype(int))


def idx_a_ny(i):
    t = dt.datetime(2020, 1, 1, tzinfo=dt.UTC) + dt.timedelta(minutes=int(i))
    return t.astimezone(NY)


def desfase_ny(n=N):
    """Minutos que hay que sumar a UTC para tener hora de Nueva York, por minuto de la rejilla."""
    horas = n // 60 + 1
    base = dt.datetime(2020, 1, 1, tzinfo=dt.UTC)
    d = np.array([int((base + dt.timedelta(hours=h)).astimezone(NY).utcoffset().total_seconds() // 60)
                  for h in range(horas)])
    return np.repeat(d, 60)[:n]


def dia_semana(i):
    """0 = lunes (2020-01-01 fue miercoles)."""
    return (np.asarray(i) // 1440 + 2) % 7


def mes(i):
    """Mes del calendario como entero (bloque de remuestreo)."""
    return (T0 + np.asarray(i, dtype="timedelta64[m]")).astype("datetime64[M]").astype(int)


# ---------------------------------------------------------------- precio y volatilidad
def ret1(c):
    """Rendimiento logaritmico cierre a cierre; NaN si falta cualquiera de los dos cierres."""
    r = np.full(c.size, np.nan)
    r[1:] = np.log(c[1:] / c[:-1])
    return r


def acumula(x):
    """Sumas acumuladas de x (NaN fuera) y de cuantos hay: S[j] - S[i] suma x[i:j]."""
    bien = np.isfinite(x)
    s = np.concatenate([[0.0], np.cumsum(np.where(bien, x, 0.0), dtype=np.float64)])
    n = np.concatenate([[0], np.cumsum(bien, dtype=np.int64)])
    return s, n


def suma(ac, a, b, minimo=0.95):
    """Suma de x en [a, b) con la cobertura minima exigida; NaN si no llega (nunca se rellena con 0)."""
    s, n = ac
    a, b = np.asarray(a), np.asarray(b)
    fuera = (a < 0) | (b > s.size - 1) | (b <= a)
    a2, b2 = np.clip(a, 0, s.size - 1), np.clip(b, 0, s.size - 1)
    k = n[b2] - n[a2]
    v = s[b2] - s[a2]
    largo = np.maximum(b - a, 1)
    return np.where(fuera | (k < minimo * largo), np.nan, v * np.where(k > 0, largo / np.maximum(k, 1), np.nan))


def precio_antes(c, i, tope=5):
    """Ultimo cierre conocido en el instante i: c[i - 1], o como mucho `tope` minutos atras."""
    i = np.atleast_1d(np.asarray(i))
    out = np.full(i.shape, np.nan)
    for k in range(1, tope + 1):
        j = i - k
        bien = (j >= 0) & (j < c.size) & ~np.isfinite(out)
        out[bien] = c[j[bien]]
    return out


def movil(ac, n, w, minimo=0.8):
    """Media de los w minutos anteriores a cada i en [0, n]: usa x[i - w:i], todo conocido en i."""
    s, k = ac
    i = np.arange(n + 1)
    a = np.maximum(i - w, 0)
    m = k[i] - k[a]
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(m >= minimo * w, (s[i] - s[a]) / np.maximum(m, 1), np.nan)


def tercil_previo(rv24, dias=180, minimo=90):
    """Tercil (0 calma, 1 medio, 2 movido) de rv24[i] contra los valores de las 00:00 de los 180 dias anteriores."""
    n = rv24.size
    out = np.full(n, -1, np.int8)
    diario = rv24[::1440]
    for d in range(minimo, diario.size):
        h = diario[max(0, d - dias):d]
        h = h[np.isfinite(h)]
        if h.size < minimo:
            continue
        q1, q2 = np.quantile(h, [1 / 3, 2 / 3])
        x = rv24[d * 1440:(d + 1) * 1440]
        with np.errstate(invalid="ignore"):
            t = np.where(x <= q1, 0, np.where(x <= q2, 1, 2))
        out[d * 1440:(d + 1) * 1440] = np.where(np.isfinite(x), t, -1)
    return out


# ---------------------------------------------------------------- inferencia
def boot_media(x, bloque, w=None, replicas=REPLICAS, semilla=SEMILLA):
    """Media con IC95 percentil y p bilateral centrada, remuestreando bloques enteros."""
    x = np.asarray(x, float)
    bloque = np.asarray(bloque)
    w = np.ones_like(x) if w is None else np.asarray(w, float)
    bien = np.isfinite(x) & np.isfinite(w)
    x, bloque, w = x[bien], bloque[bien], w[bien]
    vacio = {"n": int(x.size), "bloques": 0, "est": np.nan, "lo": np.nan, "hi": np.nan, "p": np.nan, "n_ef": 0.0}
    if x.size < 3:
        return vacio
    _, b = np.unique(bloque, return_inverse=True)
    k = b.max() + 1
    if k < 3:
        return vacio | {"est": float(np.average(x, weights=w)), "bloques": int(k)}
    s, m = np.bincount(b, x * w, k), np.bincount(b, w, k)
    r = np.random.default_rng(semilla).integers(0, k, (replicas, k))
    est = s.sum() / m.sum()
    d = s[r].sum(1) / m[r].sum(1)
    lo, hi = np.percentile(d, [2.5, 97.5])
    e = np.abs(d - est)
    p = (1 + np.sum(e >= abs(est) - 1e-15)) / (replicas + 1)
    se = d.std(ddof=1)
    n_ef = min(x.size, x.var(ddof=1) / se**2) if se > 0 else float(x.size)
    return {"n": int(x.size), "bloques": int(k), "est": float(est), "lo": float(lo), "hi": float(hi), "p": float(p),
            "n_ef": float(n_ef)}


def boot_fun(filas, bloque, fun, replicas=REPLICAS, semilla=SEMILLA):
    """Igual, para un estadistico cualquiera: fun(filas[indices]) -> numero. filas es una matriz (n, k)."""
    filas = np.asarray(filas, float)
    bloque = np.asarray(bloque)
    _, b = np.unique(bloque, return_inverse=True)
    k = b.max() + 1 if b.size else 0
    est = float(fun(filas)) if len(filas) else np.nan
    if k < 3:
        return {"n": len(filas), "bloques": int(k), "est": est, "lo": np.nan, "hi": np.nan, "p": np.nan, "n_ef": np.nan}
    grupos = [np.flatnonzero(b == j) for j in range(k)]
    rng = np.random.default_rng(semilla)
    d = np.empty(replicas)
    for t in range(replicas):
        d[t] = fun(filas[np.concatenate([grupos[j] for j in rng.integers(0, k, k)])])
    d = d[np.isfinite(d)]
    if d.size < replicas * 0.9:
        return {"n": len(filas), "bloques": int(k), "est": est, "lo": np.nan, "hi": np.nan, "p": np.nan, "n_ef": np.nan}
    lo, hi = np.percentile(d, [2.5, 97.5])
    p = (1 + np.sum(np.abs(d - est) >= abs(est) - 1e-15)) / (d.size + 1)
    return {"n": len(filas), "bloques": int(k), "est": est, "lo": float(lo), "hi": float(hi), "p": float(p),
            "n_ef": float(k)}


def holm(ps):
    """p ajustadas de Holm; las NaN no cuentan en la familia."""
    ps = np.asarray(ps, float)
    out = np.full(ps.size, np.nan)
    bien = np.flatnonzero(np.isfinite(ps))
    orden = bien[np.argsort(ps[bien], kind="stable")]
    tope = 0.0
    for k, j in enumerate(orden):
        tope = max(tope, min(1.0, (bien.size - k) * ps[j]))
        out[j] = tope
    return out


def clase_descriptor(aj, se, p_holm_aj):
    """Regla cerrada en el preregistro: Holm en ajuste (n >= 30) y mismo signo en seleccion con IC que excluye 0.

    Si la seleccion tiene n < 30 se dice aparte; con ajuste n < 30 no hay clase."""
    if aj["n"] < 30 or not np.isfinite(aj["p"]):
        return "SIN CALIBRAR"
    if not (p_holm_aj < 0.05):
        return "RUIDO"
    if se["n"] < 30:
        return "DESCRIPTOR*" if se["n"] >= 10 and se["est"] * aj["est"] > 0 else "SIN CALIBRAR"
    if se["est"] * aj["est"] > 0 and (se["lo"] > 0 or se["hi"] < 0):
        return "DESCRIPTOR"
    return "RUIDO"


CAB_FAMILIA = ["familia", "celda", "n_aj", "bloques_aj", "n_ef_aj", "est_aj", "lo_aj", "hi_aj", "p_aj", "p_holm", "n_se",
               "n_ef_se", "est_se", "lo_se", "hi_se", "clase", "n_us", "est_us", "lo_us", "hi_us", "mantiene"]


def dif_medias(filas):
    """filas = (valor, 1 si es caso | 0 si es control): media de casos menos media de controles."""
    q = filas[:, 1] > 0.5
    return filas[q, 0].mean() - filas[~q, 0].mean() if q.any() and not q.all() else np.nan


def dif_cola(filas, parte=0.05):
    """Media del peor 5 % (con peso fraccional) de los casos menos la de los controles."""
    out = []
    for q in (filas[:, 1] > 0.5, filas[:, 1] < 0.5):
        x = np.sort(filas[q, 0])
        if x.size < 1 / parte:
            return np.nan
        k = parte * x.size
        e = int(k)
        out.append((x[:e].sum() + (k - e) * x[e]) / k)
    return out[0] - out[1]


for _f in (dif_medias, dif_cola):
    _f.casos = lambda filas: (filas[:, 1] > 0.5).sum()


def familia(nombre, celdas, purga=1440):
    """Contrasta una familia. celdas: clave -> (t, filas) para medias, o (t, filas, fun) para otro estadistico.

    El tramo ya usado solo se calcula para lo que pasa ajuste y seleccion; lo demas queda como «no mirado»."""
    res = {}
    for clave, celda in celdas.items():
        t, filas = np.asarray(celda[0]), np.asarray(celda[1], float)
        fun = celda[2] if len(celda) > 2 else None
        bien = np.isfinite(filas) if filas.ndim == 1 else np.isfinite(filas).all(1)
        t, filas = t[bien], filas[bien]
        m = muestra(t, purga)

        def mide(k, t=t, filas=filas, fun=fun, m=m):
            q = m == k
            if fun is None:
                return boot_media(filas[q], mes(t[q]))
            r = boot_fun(filas[q], mes(t[q]), fun)
            if hasattr(fun, "casos"):  # n = casos tratados, sin contar las filas de control
                r["n"] = int(fun.casos(filas[q]))
            return r
        res[clave] = (mide("ajuste"), mide("seleccion"), mide)
    claves = list(res)
    ph = holm([res[k][0]["p"] if res[k][0]["n"] >= 30 else np.nan for k in claves])
    salida = []
    for k, h in zip(claves, ph, strict=True):
        aj, se, mide = res[k]
        cl = clase_descriptor(aj, se, h)
        us = {"n": "no mirado", "est": np.nan, "lo": np.nan, "hi": np.nan}
        mant = "NA"
        if cl.startswith("DESCRIPTOR"):
            us = mide("usado")
            mant = "si" if us["est"] * aj["est"] > 0 and (us["lo"] > 0 or us["hi"] < 0) else "no"
        salida.append([nombre, k, aj["n"], aj["bloques"], round(aj["n_ef"], 1), aj["est"], aj["lo"], aj["hi"], aj["p"], float(h),
                       se["n"], round(se["n_ef"], 1), se["est"], se["lo"], se["hi"], cl, us["n"], us["est"], us["lo"], us["hi"], mant])
    return salida


def escribe(ruta, cab, filas):
    with open(ruta, "w", encoding="utf-8") as f:
        f.write("\t".join(cab) + "\n")
        for fila in filas:
            f.write("\t".join("NA" if isinstance(v, float) and not np.isfinite(v) else
                              (f"{v:.6g}" if isinstance(v, float) else str(v)) for v in fila) + "\n")


AQUI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESULTADOS = os.path.join(AQUI, "resultados")
SALIDA = os.environ.get("TCTX_SALIDA", RESULTADOS)
INSUMOS = os.environ.get("TCTX_INSUMOS", "/home/impl/insumos/trading12")
