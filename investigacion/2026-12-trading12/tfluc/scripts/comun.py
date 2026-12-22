"""Piezas comunes de TFLU (T50, T55 y T58): rejilla de 1 minuto, tramos, sesiones, posiciones con barreras y registro de resultados.

Convenio de tiempo (R1): el minuto i va de ORIGEN + i a ORIGEN + i + 1 min y se conoce entero en i + 1. Un aviso que se
calcula «en e» usa solo minutos < e, y quien le hace caso entra o sale a la APERTURA del minuto e.
"""
from __future__ import annotations

import os
from pathlib import Path

import numpy as np
import pandas as pd
import vara as V
from vara import ORIGEN

AQUI = Path(__file__).resolve().parents[1]
TABLAS = Path(os.environ.get("TFLU_TABLAS", AQUI / "tablas"))
SALIDA = Path(os.environ.get("TFLU_SALIDA", "/datos/investigacion/trading12/tfluc"))
VISION = Path("/datos/externo/binance-vision")
OFICIAL = Path("/datos/externo/oficiales")
V2 = Path("/datos/derivados/v2")
PROPIO = Path("/datos/externo/libro-produccion")
ACTIVOS = ["BTC", "ETH", "SOL"]
MERCADOS = ["bin_perp", "byb_perp", "okx_perp", "bin_spot", "byb_spot", "okx_spot"]
FIN = pd.Timestamp(os.environ.get("TFLU_FIN", "2026-12-22"), tz="UTC")
N = int((FIN - ORIGEN).total_seconds() // 60)
COSTE = 11 + 1 + 0.5  # pb ida y vuelta: comision + diferencial + deslizamiento (200 USD); el funding va aparte
ESTRES = 2.0
TRAMOS = {"ajuste": ("2020-01-01", "2024-01-01"), "seleccion": ("2024-01-01", "2025-07-01"),
          "usado": ("2025-07-01", "2026-12-16")}
if os.environ.get("TFLU_FUTURO"):  # confirma.py: "desde,hasta"
    TRAMOS["futuro"] = tuple(os.environ["TFLU_FUTURO"].split(","))
PROPIA = ("2026-11-09", "2026-12-22")  # captura propia de liquidaciones y de las nueve bolsas


def pide(argv: list[str]) -> tuple[list[str], str]:
    """Tramos pedidos (por omision ajuste y seleccion) y sufijo de sus tablas."""
    t = [t for t in TRAMOS if t in argv] or ["ajuste", "seleccion"]
    return t, "" if "ajuste" in t else "_" + t[-1]


def congelado() -> pd.DataFrame:
    """Celdas congeladas; con TFLU_LECTURA, solo las de esa lectura de confirma.py."""
    d, x = pd.read_csv(AQUI / "preregistro/CONGELADO.tsv", sep="\t"), os.environ.get("TFLU_LECTURA")
    return d[d["lectura"] == x] if x else d


def a_minuto(fecha) -> int:
    return int((pd.Timestamp(fecha, tz="UTC") - ORIGEN).total_seconds() // 60)


def a_fecha(i):
    return ORIGEN + pd.to_timedelta(np.asarray(i), unit="min")


def carga(s: str, series: list[str], hasta: int | None = None) -> dict[str, np.ndarray]:
    """Series de una moneda, opcionalmente CORTADAS en el minuto `hasta` (excluido): asi se prueba R1."""
    return {k: np.array(np.load(SALIDA / "base" / f"{s}_{k}.npy", mmap_mode="r")[:hasta], dtype=float) for k in series}


def conexion():
    import duckdb

    (SALIDA / "tmp").mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.execute(f"SET memory_limit='5GB'; SET threads=6; SET temp_directory='{SALIDA}/tmp'; SET TimeZone='UTC'")
    return con


def tramo_de(e, h: int = 0) -> np.ndarray:
    """Tramo del minuto e; vacio si el horizonte h cruza el final del tramo (purga)."""
    e = np.asarray(e)
    out = np.full(len(e), "", dtype=object)
    for nom, (a, z) in TRAMOS.items():
        out[(e >= a_minuto(a)) & (e + h <= a_minuto(z))] = nom
    return out


def mes_de(e) -> np.ndarray:
    t = a_fecha(e)
    return t.year.to_numpy() * 12 + t.month.to_numpy() - 1


def meses(tramo: str, desde: str | None = None) -> np.ndarray:
    a, z = TRAMOS[tramo]
    a = max(a, desde) if desde else a
    return np.unique(mes_de(np.arange(a_minuto(a), a_minuto(z), 1440)))


def sesion(e) -> np.ndarray:
    """finde (sab y dom UTC), eeuu (09:30-16:00 de Nueva York, laborable), madrugada (06:00-12:00Z) o resto."""
    t = a_fecha(e)
    ny = t.tz_convert("America/New_York")
    m = ny.hour.to_numpy() * 60 + ny.minute.to_numpy()
    h = t.hour.to_numpy()
    finde = t.dayofweek.to_numpy() >= 5
    return np.select([finde, (m >= 570) & (m < 960), (h >= 6) & (h < 12)], ["finde", "eeuu", "madrugada"], "resto")


def celda(e) -> np.ndarray:
    """Celda de la tasa base: trimestre x hora UTC x (fin de semana o no)."""
    t = a_fecha(e)
    trim = t.year.to_numpy() * 4 + (t.month.to_numpy() - 1) // 3
    return (trim * 24 + t.hour.to_numpy()) * 2 + (t.dayofweek.to_numpy() >= 5)


def suma_movil(x: np.ndarray, m: int, minimo: float = 0.9) -> np.ndarray:
    """Suma de los m valores anteriores a cada indice (x[i-m:i]); NaN si falta mas del 10 % de ellos. Longitud n + 1."""
    v = np.isfinite(x)
    ac, an = np.r_[0, np.cumsum(np.where(v, x, 0.0))], np.r_[0, np.cumsum(v)]
    out = np.full(len(x) + 1, np.nan)
    s, n = ac[m:] - ac[:-m], an[m:] - an[:-m]
    out[m:] = np.where(n >= minimo * m, s, np.nan)
    return out


def sigma_diaria(s: str, hasta: int | None = None) -> np.ndarray:
    """Sigma diaria prevista por M1 para cada dia UTC, hecha con dias anteriores (elemento d = dia d)."""
    return V.sigma_m1(carga(s, ["c"], hasta)["c"])


def sigma_en(sig: np.ndarray, e, m: float) -> np.ndarray:
    """Sigma de M1 vigente en el minuto e llevada a m minutos con la raiz del tiempo."""
    d = np.asarray(e) // 1440
    s = np.full(len(d), np.nan)
    ok = d < len(sig)
    s[ok] = sig[d[ok]]
    return s * np.sqrt(np.asarray(m) / 1440)


def tercil(sig: np.ndarray, e, minimo: int = 180, ventana: int = 365) -> np.ndarray:
    """0 calma, 1 medio, 2 movido: la sigma del dia contra los terciles de los 365 dias ANTERIORES (-1 sin historia)."""
    s = pd.Series(sig)
    q1, q2 = (s.shift().rolling(ventana, min_periods=minimo).quantile(q).to_numpy() for q in (1 / 3, 2 / 3))
    t = np.where(np.isfinite(sig) & np.isfinite(q1), (sig > q1).astype(int) + (sig > q2), -1)
    d = np.asarray(e) // 1440
    out = np.full(len(d), -1)
    ok = d < len(t)
    out[ok] = t[d[ok]]
    return out


def posiciones(b: dict, e, lado, tp, sl, m, trozo: int = 6_000_000) -> pd.DataFrame:
    """Entra a la apertura del minuto e del lado `lado`; objetivo a +tp, stop a -sl (fracciones) y cierre a los m minutos.

    Columnas: sal (minuto en que sale), res (1 objetivo, -1 stop, 0 vence), pb (bruto), fund (pagado, pb). Objetivo y stop en
    el mismo minuto = stop; si el minuto abre mas alla del stop, sale a esa apertura. NaN si falta mas del 5 % de los minutos.
    """
    e = np.asarray(e, dtype=np.int64)
    n = len(e)
    lado = np.broadcast_to(np.asarray(lado, float), n)
    tp, sl = (np.broadcast_to(np.asarray(x, float), n) for x in (tp, sl))
    m = np.broadcast_to(np.asarray(m, dtype=np.int64), n)
    out = {"sal": np.full(n, -1, dtype=np.int64), "res": np.full(n, np.nan), "pb": np.full(n, np.nan), "fund": np.full(n, np.nan)}
    largo = len(b["c"])
    malos = np.r_[0, np.cumsum(~np.isfinite(b["c"]))]
    ac_f = np.r_[0, np.cumsum(np.nan_to_num(b["fund"]))] * 1e4
    sin_f = np.r_[0, np.cumsum(~np.isfinite(b["fund"]))]
    ok = (e >= 0) & (e + m <= largo) & (m > 0) & np.isfinite(tp) & np.isfinite(sl)
    v = np.flatnonzero(ok)
    v = v[np.isfinite(b["o"][e[v]]) & (malos[e[v] + m[v]] - malos[e[v]] <= 0.05 * m[v])]
    v = v[np.argsort(m[v], kind="stable")]
    a = 0
    while a < len(v):
        z = a + 1
        paso = max(1, trozo // int(m[v[min(a + 1000, len(v) - 1)]]))
        z = min(len(v), a + paso)
        q = v[a:z]
        a = z
        mm = int(m[q].max())
        rel = np.arange(mm)
        ix = np.minimum(e[q][:, None] + rel, largo - 1)
        fuera = rel >= m[q][:, None]
        p, sg = b["o"][e[q]], lado[q]
        hi, lo = b["h"][ix] / p[:, None] - 1, b["l"][ix] / p[:, None] - 1
        fav = np.where(sg[:, None] > 0, hi, -lo)
        con = np.where(sg[:, None] > 0, -lo, hi)
        fav[fuera | ~np.isfinite(fav)] = -9
        con[fuera | ~np.isfinite(con)] = -9

        def primero(x, nivel):
            t = x >= nivel[:, None]
            i = np.argmax(t, 1)
            return np.where(t[np.arange(len(t)), i], i, 10**9)

        tg, ts = primero(fav, tp[q]), primero(con, sl[q])
        c = np.where(fuera, np.nan, b["c"][ix])
        ult = mm - 1 - np.argmax(np.isfinite(c[:, ::-1]), 1)
        gana, pierde = tg < ts, (ts <= tg) & (ts < 10**9)
        sal = np.where(gana, tg, np.where(pierde, ts, m[q] - 1))
        abre = sg * (b["o"][np.minimum(e[q] + sal, largo - 1)] / p - 1)
        stop = np.where(np.isfinite(abre), np.minimum(-sl[q], abre), -sl[q])
        r = np.where(gana, tp[q], np.where(pierde, stop, sg * (c[np.arange(len(q)), ult] / p - 1)))
        out["sal"][q], out["res"][q], out["pb"][q] = e[q] + sal, np.where(gana, 1, np.where(pierde, -1, 0)), r * 1e4
        w = np.minimum(e[q] + sal + 2, len(ac_f) - 1)
        out["fund"][q] = np.where(sin_f[w] == sin_f[e[q] + 1], sg * (ac_f[w] - ac_f[e[q] + 1]), np.nan)
    return pd.DataFrame(out)


def cierra_en(b: dict, e, lado, x) -> tuple[np.ndarray, np.ndarray]:
    """Bruto y funding (pb) de cerrar a la apertura del minuto x una posicion abierta a la apertura del minuto e."""
    e, x = np.asarray(e), np.asarray(x)
    ac_f = np.r_[0, np.cumsum(np.nan_to_num(b["fund"]))] * 1e4
    return lado * (b["o"][x] / b["o"][e] - 1) * 1e4, lado * (ac_f[x] - ac_f[e + 1])


HIPOTESIS = ["familia", "hipotesis", "celda", "estado", "tramo", "n", "n_ef", "valor", "control", "efecto", "li", "ls", "p", "unidad", "nota", "neto", "neto_li", "neto_ls"]


def anota(filas: list[dict], fichero: str) -> pd.DataFrame:
    """Guarda las filas de una medicion con las columnas comunes; de aqui sale despues HIPOTESIS.tsv. Fuera de ajuste y seleccion solo guarda lo congelado."""
    d = pd.DataFrame(filas).reindex(columns=HIPOTESIS)
    if d["tramo"].isin(["usado", "futuro"]).all():  # el tramo ya usado y el futuro solo se leen para lo congelado
        d = d.merge(congelado()[["familia", "hipotesis", "celda"]], on=["familia", "hipotesis", "celda"])
    TABLAS.mkdir(exist_ok=True)
    d.to_csv(TABLAS / fichero, sep="\t", index=False, float_format="%.6g")
    return d
