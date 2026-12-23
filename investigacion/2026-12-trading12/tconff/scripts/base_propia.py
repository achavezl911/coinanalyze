"""La base del estudio rehecha con su base.py sobre la cinta reparada, y con las metricas de UNA sola copia: las bajadas otra vez por baja_metricas.py.

  base_propia.py              escribe DATOS/estudio/base (vacia desde el 2026-11-16) y tablas/BASE.tsv: que cambia frente a la copia compartida
  base_propia.py metricas     solo el OI y el ratio de cuentas, sobre la base ya hecha (tras bajar mas dias)

La copia compartida (bajada el 2026-12-16) lleva el OI cinco minutos antes de tiempo del 2026-07-21/22 al 2026-11-15. No se toca: aqui se ve por enlaces.
La cinta derivada (v2), que da el OI hasta el 2026-11-12, salio de esa misma copia: desde el 2026-07-20 el OI de esta base es TODO de la bajada nueva.
De los dias 2026-11-13..15 solo se cuentan valores distintos; ninguna medida los lee.
"""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

DATOS = Path(os.environ.get("TCONFF_DATOS", "/datos/investigacion/trading12/tconff"))
os.environ["TFLU_SALIDA"] = str(DATOS / "estudio")
AQUI = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AQUI.parent / "tfluc/scripts"))

import base as B  # noqa: E402
import comun as C  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

DESDE, CIEGO = C.a_minuto("2026-07-20"), C.a_minuto("2026-11-16")
FRESCAS = DATOS / "metrics"
VISTA = DATOS / "vision"


def vista() -> int:
    """binance-vision por enlaces, con los dias bajados otra vez en lugar de los compartidos."""
    shutil.rmtree(VISTA, ignore_errors=True)
    (VISTA / "metrics").mkdir(parents=True)
    for x in ("klines", "funding", "bookdepth"):
        (VISTA / x).symlink_to(C.VISION / x)
    n = 0
    for s in C.ACTIVOS:
        for f in (C.VISION / "metrics").glob(f"{s}USDT-metrics-*.zip"):
            mia = FRESCAS / f.name
            n += mia.exists()
            (VISTA / "metrics" / f.name).symlink_to(mia if mia.exists() else f)
    return n


def una_copia(s: str, b: dict) -> list[dict]:
    """Pone en b el OI de la bajada nueva desde DESDE y dice antes que cambia. Valores de la base que cambian entre las dos copias, y con cual de las dos coincide la cinta derivada (v2) en los dias que cubre."""
    filas = []
    viejo = {"oi": np.full(C.N, np.nan), "oi_bybit": np.full(C.N, np.nan), "_fin_v2": 0}
    nuevo = {"oi": np.full(C.N, np.nan), "oi_bybit": np.full(C.N, np.nan), "_fin_v2": 0}
    for vision, x in ((C.VISION, viejo), (VISTA, nuevo)):  # con _fin_v2 = 0, el OI sale entero de las metricas
        B.VISION = vision
        B.metricas(s, x)
    B.VISION = VISTA
    for nom, a, z in (("2026-07-20..2026-11-12", DESDE, C.a_minuto("2026-11-13")), ("2026-11-13..2026-11-15", C.a_minuto("2026-11-13"), CIEGO)):
        for k in ("oi", "rcta"):
            x, y, w = viejo[k][a:z], nuevo[k][a:z], b[k][a:z]
            igual = (x == y) | (np.isnan(x) & np.isnan(y))
            f = {"moneda": s, "dias": nom, "serie": k, "lecturas": int(np.isfinite(y).sum()), "distintas_entre_copias": int((~igual).sum())}
            if k == "oi":
                q = np.isfinite(w) & np.isfinite(x) & np.isfinite(y) & (x != y)
                f |= {"base_igual_a_la_buena": int((np.isclose(w, y, rtol=1e-9) & q).sum()), "base_igual_a_la_compartida": int((np.isclose(w, x, rtol=1e-9) & q).sum()), "comparables": int(q.sum())}
            filas.append(f)
    b["oi"][DESDE:CIEGO] = nuevo["oi"][DESDE:CIEGO]
    b["rcta"][DESDE:CIEGO] = nuevo["rcta"][DESDE:CIEGO]
    return filas


def de_v2(con, s: str, b: dict) -> None:
    """Las dos series como las deja base.py: la base guardada ya puede llevar encima la copia nueva."""
    x = B.flujos(con, s)
    b |= {k: x[k] for k in ("oi", "oi_bybit", "_fin_v2")}


def main() -> None:
    B.BASE.mkdir(parents=True, exist_ok=True)
    entera = sys.argv[1:] != ["metricas"]
    print("dias-moneda de la bajada nueva:", vista(), flush=True)
    B.VISION, con, filas = VISTA, C.conexion(), []
    for s in C.ACTIVOS:
        b = B.velas(s) | B.flujos(con, s) if entera else {}
        if not entera:
            de_v2(con, s, b)
        B.metricas(s, b)
        filas += una_copia(s, b)
        for k, x in b.items():
            x[CIEGO:] = np.nan
            np.save(B.BASE / f"{s}_{k}.npy", x if k in "ohlcsc" or k.startswith(("oi", "fund")) else x.astype("float32"))
        print(s, "hecho", flush=True)
    if entera:
        p, _ = B.profundidad()
        p[p["t"] < CIEGO * 60].to_parquet(B.BASE / "prof_BTC.parquet")
    d = pd.DataFrame(filas)
    (AQUI / "tablas").mkdir(exist_ok=True)
    d.to_csv(AQUI / "tablas/BASE.tsv", sep="\t", index=False)
    print(d.to_string())


if __name__ == "__main__":
    main()
