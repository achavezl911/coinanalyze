"""Eventos, sus controles (mismo dia y hora sin evento) y las medidas por ventana."""
import csv
import glob
import io
import zipfile

import numpy as np
from lib import (
    RESULTADOS,
    T0_MS,
    N,
    acumula,
    carga,
    idx,
    idx_a_ny,
    ny_a_idx,
    precio_antes,
    ret1,
    suma,
)

TIPOS = ("CPI", "NFP", "PPI", "JOLTS", "FOMC", "VTO_MES", "VTO_TRIM")
SEMANAS = [k for k in range(-8, 9) if k]


def lee_eventos():
    with open(f"{RESULTADOS}/eventos.tsv", encoding="utf-8") as f:
        filas = list(csv.DictReader(f, delimiter="\t"))
    ev = {}
    for e in filas:
        ev.setdefault(e["tipo"], []).append(idx(e["utc"]))
    return {k: np.array(sorted(v)) for k, v in ev.items()}


EV = lee_eventos()
TODOS = np.sort(np.concatenate([EV[k] for k in TIPOS]))


def otros_en(a, b, propio=None):
    """Cuantos eventos de la tabla caen en [a, b); el propio (uno solo) no cuenta."""
    n = int(np.searchsorted(TODOS, b) - np.searchsorted(TODOS, a))
    return n - (1 if propio is not None and a <= propio < b else 0)


def fechas_control(tipo, t, semanas=SEMANAS):
    """Misma hora de Nueva York (UTC en los vencimientos) y mismo dia de la semana, k semanas antes o despues."""
    if tipo.startswith("VTO"):
        return [t + 7 * 1440 * k for k in semanas]
    loc = idx_a_ny(t)
    import datetime as dt

    return [ny_a_idx(loc.date() + dt.timedelta(days=7 * k), loc.hour, loc.minute) for k in semanas]


def controles(tipo, t, a, b, semanas=SEMANAS):
    """Fechas de control sin ningun evento en [t + a, t + b)."""
    return [x for x in fechas_control(tipo, t, semanas) if x + a >= 0 and x + b <= N and otros_en(x + a, x + b) == 0]


class Precio:
    """Precio y volatilidad de un activo con las sumas ya acumuladas."""

    def __init__(self, s, *extra):
        z = carga(s, "c", "h", "l", *extra)
        self.s, self.c, self.h, self.l = s, z["c"], z["h"], z["l"]
        self.z = z
        self.r = ret1(self.c)
        self.v2 = acumula(self.r**2)

    def rv(self, a, b):
        return np.sqrt(suma(self.v2, a, b))

    def mueve(self, a, b):
        """Rendimiento logaritmico entre lo conocido en a y lo conocido en b."""
        return np.log(precio_antes(self.c, b) / precio_antes(self.c, a))


def pagos_funding(s):
    """Indices y tasas de los pagos de Binance (fraccion por periodo)."""
    i, v = [], []
    for ruta in sorted(glob.glob(f"/datos/externo/binance-vision/funding/{s}USDT-fundingRate-*.zip")):
        with zipfile.ZipFile(ruta) as z, z.open(z.namelist()[0]) as f:
            for fila in csv.reader(io.TextIOWrapper(f)):
                if fila and fila[0].isdigit():
                    i.append(round((int(fila[0]) - T0_MS) / 60000))
                    v.append(float(fila[2]))
    o = np.argsort(i)
    return np.array(i)[o], np.concatenate([[0.0], np.cumsum(np.array(v)[o])])


def funding_entre(pagos, a, b):
    """Suma de tasas con pago en (a, b]: lo que paga un largo abierto en a y cerrado en b."""
    i, ac = pagos
    return ac[np.searchsorted(i, b, side="right")] - ac[np.searchsorted(i, a, side="right")]


def lectura_evento(z, tipo, t):
    """Lo que un sistema en vivo podria decir de un evento, cada cosa con el instante en que ya se sabe.

    referencia (en t - 60): mediana de |movimiento a 60 min| de los eventos anteriores del mismo tipo, con su n.
    reaccion (en t + 15): movimiento de los primeros 15 min. ruptura (al cierre del minuto j): salida del maximo o minimo
    de las 24 h previas. trampa (240 min despues): si el precio esta otra vez dentro.
    """
    c, n = z["c"], z["c"].size
    out = {}

    def px(i):
        return float(precio_antes(c, i)[0]) if i <= n else np.nan

    if t - 60 <= n:
        ant = [e for e in EV[tipo] if e + 60 <= t - 60 and e > 0]
        m = [abs(np.log(px(e + 60) / px(e))) for e in ant]
        m = [x for x in m if np.isfinite(x)]
        out["referencia"] = (int(t - 60), len(m), float(np.median(m)) if m else None)
    if t + 15 <= n:
        out["reaccion"] = (int(t + 15), round(float(np.log(px(t + 15) / px(t))), 12))
    if t < n:
        hi, lo = np.nanmax(z["h"][t - 1440:t]), np.nanmin(z["l"][t - 1440:t])
        with np.errstate(invalid="ignore"):
            fuera = np.flatnonzero((c[t:t + 60] > hi) | (c[t:t + 60] < lo))
        if fuera.size:
            j = int(t + fuera[0])
            lado = 1 if c[j] > hi else -1
            out["ruptura"] = (j + 1, lado)
            if j + 241 <= n:
                out["trampa"] = (j + 241, bool(lado * np.log(px(j + 241) / (hi if lado > 0 else lo)) < 0))
    return out
