"""Eventos, sus controles (mismo dia y hora sin evento) y las medidas por ventana."""
import csv
import glob
import io
import zipfile

import numpy as np
from lib import SALIDA, T0_MS, N, acumula, carga, idx, idx_a_ny, ny_a_idx, precio_antes, ret1, suma

TIPOS = ("CPI", "NFP", "PPI", "JOLTS", "FOMC", "VTO_MES", "VTO_TRIM")
SEMANAS = [k for k in range(-8, 9) if k]


def lee_eventos():
    with open(f"{SALIDA}/eventos.tsv", encoding="utf-8") as f:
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
