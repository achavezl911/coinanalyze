"""Desenlace de entrar al cierre de CADA vela de cada marco (la tasa base exacta), por moneda y marco."""
from __future__ import annotations

import sys
from multiprocessing import Pool

import numpy as np
from lib import (
    ACTIVOS,
    HORIZONTE,
    MARCOS,
    SALIDA,
    carga,
    desenlaces,
    ruta_universo,
    sigma_en,
    sigma_m1,
)


def hace(x: tuple[str, str]) -> str:
    s, marco = x
    m = MARCOS[marco]
    b = carga(s, series=["o", "h", "l", "c", "fund"])
    sig = sigma_m1(b["c"])
    e = (np.arange(len(b["c"]) // m) + 1) * m
    u = desenlaces(b, e, HORIZONTE * m, sigma_en(sig, e, HORIZONTE * m))
    np.savez(ruta_universo(s, marco), e=e, **{k: v.astype(np.float64 if k == "p0" else np.float32) for k, v in u.items()})
    v = np.isfinite(u["ret"])
    return f"{s} {marco} n={len(e)} validos={int(v.sum())} sigma_h_mediana={np.nanmedian(u['sig']):.5f}"


def main() -> None:
    (SALIDA / "universo").mkdir(exist_ok=True)
    for s in ACTIVOS:
        np.save(SALIDA / "base" / f"{s}_sigma.npy", sigma_m1(carga(s, series=["c"])["c"]))
    trabajos = [(s, m) for m in MARCOS for s in ACTIVOS]
    with Pool(5) as p:
        for r in p.imap_unordered(hace, trabajos):
            print(r, flush=True)


if __name__ == "__main__":
    sys.exit(main())
