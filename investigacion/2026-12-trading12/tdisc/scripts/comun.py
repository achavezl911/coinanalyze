"""Piezas comunes de TDIS: reloj, tramos, sigma de M1, terciles, sesiones, barreras, contrastes y registro de resultados.

`sigma_m1`, `contra_estratos`, `media` y `holm` son las de `tdiv/scripts/lib.py` (T47), que a su vez repite la cuenta de M1 de
`investigacion/2026-12-revision/scripts/m1.py`; la sesion y el tercil son los de `tflu/scripts/comun.py` (T50). Misma vara, mismas cifras.

Convenio de tiempo (R1): el minuto i va de ORIGEN + i a ORIGEN + i + 1 min. Un aviso que se conoce al cierre del minuto i - 1 entra a
la APERTURA del minuto i. Nada de lo que decide en i usa un minuto >= i; los desenlaces si.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
from base import ACTIVOS, ORIGEN, SALIDA, carga, pagos_de
from numpy.lib.stride_tricks import sliding_window_view

AQUI = Path(__file__).resolve().parents[1]
TABLAS = AQUI / "tablas"
COMISION, DIFERENCIAL, DESLIZAMIENTO = 11.0, 1.0, 0.5  # pb ida y vuelta, 200 USD de nominal (los de T46)
COSTE = COMISION + DIFERENCIAL + DESLIZAMIENTO
ESTRES = 2.0
SEMILLA, REPLICAS = 32052, 10_000
TRAMOS = {"ajuste": ("2020-01-01", "2024-01-01"), "seleccion": ("2024-01-01", "2025-07-01"), "usado": ("2025-07-01", "2026-12-16")}
SERIES_FLUJO = ["v", "dperp", "vspot", "dspot"]


# ------------------------------------------------------------------ reloj y tramos
def a_minuto(fecha: str) -> int:
    return int((pd.Timestamp(fecha, tz="UTC") - ORIGEN).total_seconds() // 60)


def a_fecha(i):
    return ORIGEN + pd.to_timedelta(np.asarray(i), unit="min")


def tramo_de(e, m: int = 0) -> np.ndarray:
    """Tramo del minuto e; vacio si el horizonte m cruza el final del tramo (purga)."""
    e = np.asarray(e)
    out = np.full(len(e), "", dtype=object)
    for nom, (a, z) in TRAMOS.items():
        out[(e >= a_minuto(a)) & (e + m <= a_minuto(z))] = nom
    return out


def mes_de(e) -> np.ndarray:
    t = a_fecha(e)
    return t.year.to_numpy() * 12 + t.month.to_numpy() - 1


def trimestre_de(e) -> np.ndarray:
    return mes_de(e) // 3


def bloques(tramo: str, desde: int = 0, trimestral: bool = False) -> np.ndarray:
    a, z = (a_minuto(x) for x in TRAMOS[tramo])
    x = np.arange(max(a, desde), z, 1440)
    return np.unique(trimestre_de(x) if trimestral else mes_de(x))


def sesion(e) -> np.ndarray:
    """finde (sab y dom UTC), eeuu (09:30-16:00 de Nueva York, laborable), madrugada (06:00-12:00Z: noche en America) o resto."""
    t = a_fecha(e)
    ny = t.tz_convert("America/New_York")
    m = ny.hour.to_numpy() * 60 + ny.minute.to_numpy()
    h = t.hour.to_numpy()
    return np.select([t.day_of_week.to_numpy() >= 5, (m >= 570) & (m < 960), (h >= 6) & (h < 12)], ["finde", "eeuu", "madrugada"], "resto")


def celda(e) -> np.ndarray:
    """Celda de la tasa base: trimestre x hora UTC x (fin de semana o no)."""
    t = a_fecha(e)
    return (trimestre_de(e) * 24 + t.hour.to_numpy()) * 2 + (t.day_of_week.to_numpy() >= 5)


# ------------------------------------------------------------------ sigma de M1 y terciles
def rv_diaria(c: np.ndarray) -> np.ndarray:
    n5 = len(c) // 5
    c5 = c[4: n5 * 5: 5]
    r2 = np.full(n5, np.nan)
    r2[1:] = np.diff(np.log(c5)) ** 2
    d = n5 // 288
    return r2[: d * 288].reshape(d, 288).sum(1)


def sigma_m1(c: np.ndarray) -> np.ndarray:
    """Sigma diaria prevista por M1 (HAR en ln RV: ayer, 7 d, 30 d; reajuste mensual, 365 dias minimos).

    Elemento d = prevision para el dia UTC d hecha con dias < d: existe desde las 00:00Z del dia d. Hay un elemento de mas, el dia
    en curso.
    """
    rv = rv_diaria(c)
    dias = len(c) // 1440 + 1
    z = np.full(dias, np.nan)
    with np.errstate(all="ignore"):
        z[: len(rv)] = np.log(np.where(rv > 0, rv, np.nan))
    s = pd.Series(z)
    x = np.stack([np.ones(dias), *[s.shift().rolling(k).mean().to_numpy() for k in (1, 7, 30)]], 1)
    ok = np.isfinite(x).all(1)
    ent = ok & np.isfinite(z)
    fechas = ORIGEN + pd.to_timedelta(np.arange(dias), unit="D")
    mes = fechas.year.to_numpy() * 12 + fechas.month.to_numpy()
    f = np.full(dias, np.nan)
    w, hecho = None, None
    for i in range(dias):
        if not ok[i]:
            continue
        if hecho != mes[i]:
            j = np.flatnonzero(ent[:i])
            if len(j) < 365:
                continue
            w = np.linalg.lstsq(x[j], z[j], rcond=None)[0]
            hecho = mes[i]
        f[i] = x[i] @ w
    return np.sqrt(np.exp(f))


def sigma_en(sig: np.ndarray, e, m: float) -> np.ndarray:
    """Sigma de M1 vigente en el minuto e llevada a m minutos con la raiz del tiempo."""
    d = np.asarray(e) // 1440
    s = np.full(len(d), np.nan)
    ok = d < len(sig)
    s[ok] = sig[d[ok]]
    return s * np.sqrt(np.asarray(m) / 1440)


def tercil(sig: np.ndarray, e, minimo: int = 180, ventana: int = 365) -> np.ndarray:
    """0 tranquilo, 1 medio, 2 movido: la sigma del dia contra los terciles de los 365 dias ANTERIORES (-1 sin historia)."""
    s = pd.Series(sig)
    q1, q2 = (s.shift().rolling(ventana, min_periods=minimo).quantile(q).to_numpy() for q in (1 / 3, 2 / 3))
    t = np.where(np.isfinite(sig) & np.isfinite(q1), (sig > q1).astype(int) + (sig > q2), -1)
    d = np.asarray(e) // 1440
    out = np.full(len(d), -1)
    ok = d < len(t)
    out[ok] = t[d[ok]]
    return out


# ------------------------------------------------------------------ series moviles
def suma_movil(x: np.ndarray, m: int, minimo: float = 0.9) -> np.ndarray:
    """Suma de los m valores ANTERIORES a cada indice (x[i-m:i]); NaN si falta mas del 10 %. Longitud n + 1."""
    v = np.isfinite(x)
    ac, an = np.r_[0, np.cumsum(np.where(v, x, 0.0))], np.r_[0, np.cumsum(v)]
    out = np.full(len(x) + 1, np.nan)
    s, n = ac[m:] - ac[:-m], an[m:] - an[:-m]
    out[m:] = np.where(n >= minimo * m, s, np.nan)
    return out


def ultimo(x: np.ndarray, tope: int) -> np.ndarray:
    """Ultimo valor conocido ANTES de cada indice (x[<i]), de hace `tope` minutos como mucho. Longitud n + 1."""
    n = len(x)
    i = np.where(np.isfinite(x), np.arange(n), -1)
    i = np.r_[-1, np.maximum.accumulate(i)]
    out = np.full(n + 1, np.nan)
    ok = (i >= 0) & (np.arange(n + 1) - i <= tope)
    out[ok] = x[i[ok]]
    return out


def extremo_movil(x: np.ndarray, m: int, minimo: bool) -> np.ndarray:
    """Minimo (o maximo) de x[i-m:i]; NaN si falta mas del 10 %. Longitud n + 1."""
    s = pd.Series(x).rolling(m, min_periods=int(0.9 * m))
    return np.r_[np.nan, (s.min() if minimo else s.max()).to_numpy()]


def percentil_previo(x: np.ndarray, n: int, q: float, minimo: int) -> np.ndarray:
    """Percentil q de los n valores ANTERIORES a cada uno (sin el propio)."""
    return pd.Series(x).shift().rolling(n, min_periods=minimo).quantile(q).to_numpy()


def velas(b: dict, m: int, claves=("o", "h", "l", "c", "v", "dperp", "vspot", "dspot")) -> dict[str, np.ndarray]:
    """Velas CERRADAS de m minutos; con menos del 90 % de sus minutos con precio, NaN."""
    n = len(b["c"]) // m
    c = b["c"][: n * m].reshape(n, m)
    hay = np.isfinite(c)
    ok = hay.mean(1) >= 0.9
    out, filas = {"ok": ok}, np.arange(n)
    with np.errstate(all="ignore"):
        for k in claves:
            f = b[k][: n * m].reshape(n, m)
            if k == "o":
                x = f[filas, np.argmax(hay, 1)]
            elif k == "c":
                x = f[filas, m - 1 - np.argmax(hay[:, ::-1], 1)]
            elif k in ("h", "l"):
                x = (np.fmax if k == "h" else np.fmin).reduce(f, 1)
            else:
                sano = np.isfinite(f).mean(1) >= 0.9
                x = np.where(sano, np.nansum(f, 1), np.nan)
            out[k] = np.where(ok, x, np.nan)
    return out


def atr(v: dict, n: int = 14) -> np.ndarray:
    """ATR simple de n velas cerradas (la media de sus rangos verdaderos), incluida la propia."""
    ant = np.r_[np.nan, v["c"][:-1]]
    tr = np.fmax(v["h"] - v["l"], np.fmax(np.abs(v["h"] - ant), np.abs(v["l"] - ant)))
    return pd.Series(tr).rolling(n).mean().to_numpy()


def pivotes(x: np.ndarray, k: int = 3) -> np.ndarray:
    """Maximos fractales: mayor que las k velas anteriores y no menor que las k siguientes. Existe al cierre de la vela p + k."""
    if len(x) < 2 * k + 1:
        return np.empty(0, dtype=int)
    w = sliding_window_view(x, 2 * k + 1)
    centro = w[:, k]
    izq, der = w[:, :k].max(1), w[:, k + 1:].max(1)
    with np.errstate(invalid="ignore"):
        return np.flatnonzero((centro > izq) & (centro >= der)) + k


# ------------------------------------------------------------------ operaciones simuladas
class Precio:
    """Precio de 1 min de una moneda y sus pagos de funding acumulados, para simular salidas."""

    def __init__(self, s: str, hasta: int | None = None):
        self.s = s
        self.b = carga(s, ["o", "h", "l", "c"], hasta)
        self.n = len(self.b["c"])
        self.malos = np.r_[0, np.cumsum(~np.isfinite(self.b["c"]))]
        p = pagos_de(s, "binance")
        f = np.zeros(self.n)
        ok = p["i"].to_numpy() < self.n
        f[p["i"].to_numpy()[ok]] = p["tasa"].to_numpy()[ok]
        self.fund = np.r_[0, np.cumsum(f)] * 1e4  # pb pagados por el largo en los minutos < i
        self.fund_ini, self.fund_fin = int(p["i"].min()), int(p["i"].max()) + 480
        self.sig = sigma_m1(self.b["c"])

    def entra(self, e) -> np.ndarray:
        """Precio de entrada: apertura del minuto e (NaN si no hay)."""
        e = np.asarray(e)
        out = np.full(len(e), np.nan)
        ok = (e >= 0) & (e < self.n)
        out[ok] = self.b["o"][e[ok]]
        return out

    def recorrido(self, e, lado, m: int, trozo: int = 6_000_000):
        """Genera (indices, a_favor, en_contra, cierre): matrices n x m en fraccion de la entrada, vistas desde el lado."""
        e, lado = np.asarray(e, dtype=np.int64), np.asarray(lado, dtype=float)
        val = np.flatnonzero((e >= 0) & (e + m <= self.n))
        p = self.b["o"][e[val]]
        val = val[np.isfinite(p) & (self.malos[e[val] + m] - self.malos[e[val]] <= 0.05 * m)]
        rel = np.arange(m)
        for a in range(0, len(val), max(1, trozo // m)):
            q = val[a: a + max(1, trozo // m)]
            ix = e[q][:, None] + rel
            p, s = self.b["o"][e[q]][:, None], lado[q][:, None]
            hi, lo, c = (s * (self.b[k][ix] / p - 1) for k in ("h", "l", "c"))
            yield q, np.fmax(hi, lo), -np.fmin(hi, lo), c


CAMPOS = ["sal", "res", "pb", "fund", "mae", "mfe", "ret", "mae_m", "mfe_m", "pasa"]


def posiciones(px: Precio, e, lado, tp, sl, m: int) -> pd.DataFrame:
    """Entra a la apertura de e; objetivo a +tp, stop a -sl (fraccion de la entrada; NaN = sin esa barrera) y cierre a los m minutos.

    sal: minuto de salida (0..m-1); res: 1 objetivo, -1 stop, 0 vence; pb: bruto; fund: pagado (pb, con signo del lado); mae, mfe:
    recorrido en contra y a favor hasta salir; ret, mae_m, mfe_m: retorno y recorridos en TODO el horizonte; pasa: lo que el precio
    siguio mas alla del stop en la hora siguiente al toque. Las dos barreras en el mismo minuto = stop. Si el minuto abre mas alla del
    stop, sale a esa apertura.
    """
    e, lado = np.asarray(e, dtype=np.int64), np.broadcast_to(np.asarray(lado, float), (len(e),))
    tp, sl = (np.broadcast_to(np.asarray(x, float), (len(e),)) for x in (tp, sl))
    out = {k: np.full(len(e), np.nan) for k in CAMPOS}
    for q, fav, con, c in px.recorrido(e, lado, m):
        f0, c0 = np.where(np.isfinite(fav), fav, -np.inf), np.where(np.isfinite(con), con, -np.inf)
        n = np.arange(len(q))

        def primero(x, nivel, n=n):
            with np.errstate(invalid="ignore"):
                t = x >= nivel[:, None]
            i = np.argmax(t, 1)
            return np.where(t[n, i], i, m)

        a, b = primero(f0, tp[q]), primero(c0, sl[q])
        gana, pierde = a < b, (b <= a) & (b < m)
        sal = np.where(gana, a, np.where(pierde, b, m - 1))
        hay = np.isfinite(c)
        ult = m - 1 - np.argmax(hay[:, ::-1], 1)
        ret = c[n, ult]
        abre = lado[q] * (px.b["o"][e[q] + sal] / px.b["o"][e[q]] - 1)
        stop = np.where(np.isfinite(abre), np.minimum(-sl[q], abre), -sl[q])
        r = np.where(gana, tp[q], np.where(pierde, stop, ret))
        mf, mc = np.maximum.accumulate(f0, 1), np.maximum.accumulate(c0, 1)
        z = e[q] + sal + 1
        ini = e[q]
        fu = lado[q] * (px.fund[z] - px.fund[np.minimum(ini + 1, px.n)])
        ok = (ini >= px.fund_ini) & (z <= px.fund_fin)
        sig = np.minimum(sal + 60, m - 1)
        out["sal"][q], out["res"][q], out["pb"][q] = sal, np.where(gana, 1, np.where(pierde, -1, 0)), r * 1e4
        out["fund"][q] = np.where(ok, fu, np.nan)
        out["mae"][q], out["mfe"][q] = np.maximum(mc[n, sal], 0), np.maximum(mf[n, sal], 0)
        out["ret"][q], out["mae_m"][q], out["mfe_m"][q] = ret, np.maximum(mc[:, -1], 0), np.maximum(mf[:, -1], 0)
        # recorrido en contra maximo dentro de la hora siguiente al toque (recortado al horizonte)
        w = np.where(np.arange(m)[None, :] <= sig[:, None], c0, -np.inf)
        w = np.where(np.arange(m)[None, :] >= sal[:, None], w, -np.inf)
        out["pasa"][q] = np.where(pierde, w.max(1) - sl[q], np.nan)
    d = pd.DataFrame(out)
    d["neto"] = d["pb"] - d["fund"] - COSTE
    return d


# ------------------------------------------------------------------ contrastes
_PESOS: dict[int, np.ndarray] = {}


def pesos(k: int) -> np.ndarray:
    if k not in _PESOS:
        _PESOS[k] = np.random.default_rng(SEMILLA).multinomial(k, [1 / k] * k, REPLICAS).astype(float)
    return _PESOS[k]


def _p(x: float, bs: np.ndarray) -> tuple[float, float, float]:
    bs = bs[np.isfinite(bs)]
    if len(bs) < REPLICAS / 2 or not np.isfinite(x):
        return np.nan, np.nan, np.nan
    lo, hi = np.quantile(bs, [0.025, 0.975])
    return lo, hi, (1 + (np.abs(bs - x) >= abs(x)).sum()) / (1 + len(bs))


NADA = {"n": 0, "nc": 0, "x": np.nan, "li": np.nan, "ls": np.nan, "p": np.nan, "control": np.nan}


def media(y, bloque, todos: np.ndarray) -> dict:
    """Media con IC 95 % por remuestreo de bloques. `todos` = los bloques del tramo (tambien los que no tienen casos)."""
    y = np.asarray(y, float)
    ok = np.isfinite(y)
    y, i = y[ok], np.searchsorted(todos, np.asarray(bloque)[ok])
    k = len(todos)
    if len(y) == 0:
        return dict(NADA)
    w = pesos(k)
    with np.errstate(all="ignore"):
        bs = (w @ np.bincount(i, y, k)) / (w @ np.bincount(i, minlength=k))
    lo, hi, p = _p(y.mean(), bs)
    return {"n": len(y), "nc": 0, "x": y.mean(), "li": lo, "ls": hi, "p": p, "control": np.nan}


def contra(y, bloque, estrato, yc, bloque_c, estrato_c, todos) -> dict:
    """Media de los casos menos la de su control, estrato a estrato (peso de cada estrato = casos), remuestreada a la vez."""
    y, yc = np.asarray(y, float), np.asarray(yc, float)
    a, c = np.isfinite(y), np.isfinite(yc)
    y, bloque, estrato = y[a], np.asarray(bloque)[a], np.asarray(estrato)[a]
    yc, bloque_c, estrato_c = yc[c], np.asarray(bloque_c)[c], np.asarray(estrato_c)[c]
    comunes = np.intersect1d(estrato, estrato_c)
    a, c = np.isin(estrato, comunes), np.isin(estrato_c, comunes)
    y, bloque, estrato, yc, bloque_c, estrato_c = y[a], bloque[a], estrato[a], yc[c], bloque_c[c], estrato_c[c]
    if len(y) == 0:
        return dict(NADA)
    k, q = len(todos), len(comunes)

    def tabla(v, bl, es):
        ij = np.searchsorted(todos, bl) * q + np.searchsorted(comunes, es)
        return np.bincount(ij, v, k * q).reshape(k, q), np.bincount(ij, minlength=k * q).reshape(k, q)

    sy, ny = tabla(y, bloque, estrato)
    sc, nc = tabla(yc, bloque_c, estrato_c)
    w = np.vstack([np.ones(k), pesos(k)])
    d = np.empty(len(w))
    with np.errstate(all="ignore"):
        for t in range(0, len(w), 2000):
            g = w[t: t + 2000]
            cn = g @ ny
            mc = np.divide(g @ sc, g @ nc)
            falta = (cn > 0) & ~np.isfinite(mc)  # estrato con casos y sin control en esa replica: fuera de esa replica
            cn = np.where(falta, 0, cn)
            mc = np.where(np.isfinite(mc), mc, 0)
            tot = cn.sum(1)
            d[t: t + 2000] = np.where(falta, 0, g @ sy).sum(1) / tot - (cn * mc).sum(1) / tot
    lo, hi, p = _p(d[0], d[1:])
    return {"n": len(y), "nc": len(yc), "x": d[0], "li": lo, "ls": hi, "p": p, "control": float(y.mean() - d[0])}


def estratos(*partes) -> np.ndarray:
    """Un entero por combinacion de factores (cada parte, un vector de enteros o de texto)."""
    cod = np.zeros(len(partes[0]), dtype=np.int64)
    for p in partes:
        c = pd.factorize(np.asarray(p), sort=True)[0].astype(np.int64) if np.asarray(p).dtype.kind in "OUS" else np.asarray(p, dtype=np.int64)
        c = c - (c.min() if len(c) else 0)
        cod = cod * (int(c.max()) + 1 if len(c) else 1) + c
    return cod


def n_efectivo(e, m) -> int:
    """Casos que no se pisan, con las monedas juntas: cuenta el que entra tras vencer el anterior."""
    e = np.asarray(e)
    m = np.broadcast_to(np.asarray(m), e.shape)
    o = np.argsort(e, kind="stable")
    libre, n = -1, 0
    for x, h in zip(e[o], m[o], strict=True):
        if x >= libre:
            n, libre = n + 1, x + h
    return n


def holm(p) -> np.ndarray:
    """p ajustada de Holm; las NaN no cuentan como prueba."""
    p = np.asarray(p, float)
    out = np.full(len(p), np.nan)
    v = np.flatnonzero(np.isfinite(p))
    o = v[np.argsort(p[v], kind="stable")]
    ac = 0.0
    for r, i in enumerate(o):
        ac = max(ac, min(1.0, (len(o) - r) * p[i]))
        out[i] = ac
    return out


class Registro:
    """Junta los contrastes de una tarea y escribe su tabla con Holm por familia y tramo, y la clase de cada hipotesis."""

    def __init__(self, tarea: str):
        self.tarea, self.filas = tarea, []

    def pon(self, familia: str, hip: str, tramo: str, r: dict, n_ef: int, unidad: str, que: str, neto: bool = False,
            estado: str = "preregistrada") -> None:
        """neto=True: la hipotesis es una ventaja neta (puede ser CANDIDATA si es positiva en los dos tramos)."""
        self.filas.append({"tarea": self.tarea, "familia": familia, "hipotesis": hip, "que": que, "estado": estado, "tramo": tramo,
                           "n": r["n"], "n_control": r["nc"], "n_ef": n_ef, "unidad": unidad, "efecto": r["x"], "li": r["li"],
                           "ls": r["ls"], "control": r["control"], "p": r["p"], "neto": neto})

    def tabla(self) -> pd.DataFrame:
        d = pd.DataFrame(self.filas)
        d["holm"] = np.nan
        d.loc[d["n_ef"] < 30, "p"] = np.nan  # SIN CALIBRAR: no cuenta como prueba
        dec = d["estado"] == "preregistrada"
        for _, ix in d[dec].groupby(["familia", "tramo"]).groups.items():
            d.loc[ix, "holm"] = holm(d.loc[ix, "p"])
        d["clase"] = ""
        for (_, _), ix in d.groupby(["familia", "hipotesis"]).groups.items():
            g = d.loc[ix].set_index("tramo")
            if (g["estado"] != "preregistrada").any():
                d.loc[ix, "clase"] = "SIN INFORMACION" if (g["estado"] == "nula por construccion").all() else "EXPLORATORIO"
                continue
            a, s = (g.loc[t] if t in g.index else None for t in ("ajuste", "seleccion"))
            if a is None or s is None or a["n_ef"] < 30 or s["n_ef"] < 30:
                k = "SIN CALIBRAR"
            elif a["holm"] < 0.05 and s["holm"] < 0.05 and a["efecto"] * s["efecto"] > 0:
                k = "CANDIDATA" if a["neto"] and a["efecto"] > 0 else "DESCRIPTOR"
            else:
                k = "RUIDO"
            d.loc[ix, "clase"] = k
        return d

    def escribe(self, nombre: str) -> pd.DataFrame:
        d = self.tabla()
        escribe(d, nombre)
        return d


def escribe(d: pd.DataFrame, nombre: str, cifras: int = 5) -> None:
    TABLAS.mkdir(exist_ok=True)
    d.to_csv(TABLAS / f"{nombre}.tsv", sep="\t", index=False, float_format=f"%.{cifras}g", na_rep="NA")


__all__ = ["ACTIVOS", "SALIDA", "carga", "pagos_de"]
