"""Cuanto ocupa al dia lo que ya se copia del libro y del flujo, y cuanto ocuparian las capturas propuestas en DISENO.md; y lo que tarda el indicador en vivo. Escribe tablas/TAMANOS.tsv y tablas/COSTE_VIVO.tsv."""
from __future__ import annotations

import gzip
import time
from decimal import Decimal

import numpy as np
import pandas as pd
from comun import ACTIVOS, PROPIO, SALIDA, TABLAS, a_minuto
from empuje import indicador, prepara
from libro import U


def main() -> None:
    filas = []
    for carpeta, patron in (("libro-minuto", "libro-minuto-*.psv.gz"), ("flujo-minuto", "flujo-minuto-*.psv.gz")):
        f = [x for x in sorted((PROPIO / "copia-dato" / carpeta).glob(patron)) if x.stat().st_size > 60]
        gz = np.array([x.stat().st_size for x in f])
        with gzip.open(f[len(f) // 2]) as g:
            crudo = lineas = 0
            for linea in g:
                crudo, lineas = crudo + len(linea), lineas + 1
        filas.append({"que": f"{carpeta}, medido", "dias": len(f), "filas_dia": lineas, "MB_dia_gz": np.median(gz) / 1e6, "MB_dia_texto": crudo / 1e6})
    d = pd.concat([pd.read_parquet(SALIDA / f"libro_{s}.parquet", columns=["i", "bolsa"]) for s in ACTIVOS])
    fd = len(d) / d["i"].floordiv(1440).nunique()
    por_foto = filas[0]["MB_dia_gz"] / filas[0]["filas_dia"]
    filas.append({"que": "propuesta A: puesto y quitado por nivel y minuto (misma forma que libro-minuto, dos cantidades por nivel), estimado", "filas_dia": round(fd), "MB_dia_gz": 2 * por_foto * fd})
    filas.append({"que": "propuesta B: compra y venta a 0,1 / 0,2 / 0,5 / 1 % por bolsa y minuto (27 filas de 8 numeros), estimado", "filas_dia": 27 * 1440, "MB_dia_texto": 27 * 1440 * 110 / 1e6})
    m = pd.concat([pd.read_parquet(SALIDA / f"muros_{s}.parquet", columns=["s", "bolsa", "muro", "usd"]) for s in ACTIVOS])
    veces = m["usd"] / [U[s][int(b.endswith("spot"))] for s, b in zip(m["s"], m["bolsa"], strict=True)]
    for k in (1, 3, 10, 30):
        filas.append({"que": f"propuesta C: niveles que saltan de una foto a otra a {k} veces el umbral de orden grande o mas (9 bolsas, 3 monedas), medido", "filas_dia": round(int((m["muro"] & (veces >= k)).sum()) / 10)})
    x = pd.DataFrame(filas)
    x.to_csv(TABLAS / "TAMANOS.tsv", sep="\t", index=False, float_format="%.4g")
    print(x.to_string(max_colwidth=130))
    filas = []
    for s in ACTIVOS:  # una lectura en vivo: una hora, con los 10 dias que necesita
        z, sig = prepara(s, a_minuto("2025-06-30"))
        a = len(z["r"]) - 10 * 1440
        corto, dias = {k: v[a:] for k, v in z.items()}, sig[a // 1440:]
        ms = []
        for _ in range(50):
            t0 = time.perf_counter()
            indicador(corto, dias, np.array([10 * 1440]))
            ms.append(1e3 * (time.perf_counter() - t0))
        filas.append({"moneda": s, "ms_mediana": np.median(ms), "ms_maximo": max(ms), "minutos_leidos": 10 * 1440})
    filas = [f | {"que": "indicador, una lectura"} for f in filas]
    # propuesta A: lo que se anade a cada cambio del libro (restar la cantidad anterior y sumar a su nivel)
    libro, pone, quita, paso = {}, {}, {}, Decimal(10)
    precios = [Decimal(60000) + Decimal(i) / 10 for i in range(1000)]
    cambios = [(precios[i], Decimal(c) / 1000) for i, c in zip(np.random.default_rng(1).integers(0, 1000, 200_000).tolist(), np.random.default_rng(2).integers(0, 5000, 200_000).tolist(), strict=True)]
    t0 = time.perf_counter()
    for pr, c in cambios:
        d = c - libro.get(pr, 0)
        libro[pr] = c
        k = pr // paso
        if d > 0:
            pone[k] = pone.get(k, 0) + d
        elif d:
            quita[k] = quita.get(k, 0) - d
    filas.append({"que": "propuesta A, por cambio del libro", "ms_mediana": 1e3 * (time.perf_counter() - t0) / len(cambios)})
    x = pd.DataFrame(filas)
    x.to_csv(TABLAS / "COSTE_VIVO.tsv", sep="\t", index=False, float_format="%.3g")
    print(x.to_string())


if __name__ == "__main__":
    main()
