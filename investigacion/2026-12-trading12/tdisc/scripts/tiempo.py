"""Lo que costaria en directo: segundos de CPU de cada familia de avisos con los ultimos 120 dias, y de la prevision de volatilidad con toda la historia."""
from __future__ import annotations

import time

import cambios as K
import comun as C
import numpy as np
import pandas as pd

DIAS = 120


def main() -> None:
    entero = C.carga
    fin = C.a_minuto("2025-06-30")
    ini = fin - DIAS * 1440
    corta = lambda s, series=None, hasta=None: {k: v[ini:] for k, v in entero(s, series, fin).items()}  # noqa: E731
    filas = []
    grupos = {"tendencias": list(K.TENDENCIAS), "divergencias": list(K.DIVERGENCIAS), "pasivos": list(K.PASIVOS), "rafaga": ["rafaga"], "salto_oi": ["salto_oi"], "empuja": ["empuja"]}
    K.C.carga = corta
    try:
        for nom, clases in grupos.items():
            t = time.process_time()
            K.todos("BTC", None, clases)
            filas.append({"pieza": nom, "datos": f"{DIAS} dias de velas de 1 min", "segundos_cpu_por_moneda": time.process_time() - t})
    finally:
        K.C.carga = entero
    c = entero("BTC", ["c"], fin)["c"]
    t = time.process_time()
    sig = C.sigma_m1(c)
    filas.append({"pieza": "volatilidad prevista (una vez al dia)", "datos": f"{len(sig)} dias", "segundos_cpu_por_moneda": time.process_time() - t})
    r = np.sort(np.random.default_rng(1).random(35000))
    t = time.process_time()
    for _ in range(10000):
        1 - np.searchsorted(r, 0.5) / len(r)
    filas.append({"pieza": "una probabilidad de cola", "datos": "35.000 recorridos ordenados", "segundos_cpu_por_moneda": (time.process_time() - t) / 10000})
    C.escribe(pd.DataFrame(filas), "X_tiempo", 3)
    print(pd.DataFrame(filas).to_string())


if __name__ == "__main__":
    main()
