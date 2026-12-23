"""Base de 1 minuto de T59-W: una matriz por serie y moneda, con el indice en minutos desde 2020-01-01T00:00Z.

Fuentes (solo lectura):
- Perpetuo USDT de Binance: velas publicas de 1 min, 2020-01..2026-12-15 (binance-vision) y 2026-12-16..21 (carpeta wyckoff).
- Contado de Binance: velas publicas de 1 min de la carpeta wyckoff (SOL desde 2020-08-11; antes no cotizaba).
- OI en monedas y funding: los de la base ya auditada de T47 (tdivc/base), que trata el OI publicado a 0 como hueco.
La unidad de la hora de apertura se decide FICHERO A FICHERO: milisegundos o microsegundos. Un dato ausente es NaN, nunca 0.
Un minuto sin operaciones que la fuente publica (volumen 0, precio repetido) es un dato y se queda.
"""
from __future__ import annotations

import io
import json
import re
import sys
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

VISION = Path("/datos/externo/binance-vision/klines")
WYCKOFF = Path("/datos/externo/wyckoff")
TDIVC = Path("/datos/investigacion/trading12/tdivc/base")
SALIDA = Path("/datos/investigacion/trading12/t59w")
ACTIVOS = ["BTC", "ETH", "SOL"]
ORIGEN = pd.Timestamp("2020-01-01", tz="UTC")
FIN = pd.Timestamp("2026-12-22", tz="UTC")
N = int((FIN - ORIGEN).total_seconds() // 60)
PERP, SPOT = ["o", "h", "l", "c", "v", "d"], ["so", "sh", "sl", "sc", "sv", "sd"]
SERIES = [*PERP, *SPOT, "oi", "fund"]


def lee_velas(crudo: bytes) -> tuple[np.ndarray, np.ndarray, str]:
    """Un csv de velas -> minuto desde el origen, [o, h, l, c, v, compra agresiva] y la unidad de tiempo del fichero."""
    d = pd.read_csv(io.BytesIO(crudo), header=0 if crudo[:1].isalpha() else None).to_numpy(dtype=float)
    t = d[:, 0]
    if (t > 1e15).all():
        unidad, t = "us", t / 1000
    elif ((t > 1e12) & (t < 1e14)).all():
        unidad = "ms"
    else:
        raise ValueError("hora de apertura en una unidad que no se reconoce, o mezclada dentro del fichero")
    ms = t - ORIGEN.value / 1e6
    if (ms % 60_000 != 0).any():
        raise ValueError("hora de apertura que no cae en un minuto exacto")
    return (ms // 60_000).astype(np.int64), d[:, [1, 2, 3, 4, 5, 9]], unidad


def _ficheros(s: str, mercado: str) -> list[Path]:
    """Mensuales y diarios sin pisarse: el diario solo entra si no hay mensual de ese mes."""
    carpetas = [VISION, WYCKOFF / "perp-1m"] if mercado == "perp" else [WYCKOFF / "spot-1m"]
    por_nombre = {f.name: f for c in carpetas for f in sorted(c.glob(f"{s}USDT-1m-*.zip"))}
    clave = {n: re.search(r"1m-(\d{4}-\d\d)(-\d\d)?\.zip$", n) for n in por_nombre}
    meses = {m.group(1) for m in clave.values() if not m.group(2)}
    return [por_nombre[n] for n, m in sorted(clave.items()) if not m.group(2) or m.group(1) not in meses]


def _pon(s: str, mercado: str) -> tuple[dict[str, np.ndarray], dict]:
    nombres = PERP if mercado == "perp" else SPOT
    out = {k: np.full(N, np.nan) for k in nombres}
    unidades: dict[str, int] = {}
    for f in _ficheros(s, mercado):
        with zipfile.ZipFile(f) as z:
            i, d, u = lee_velas(z.read(z.namelist()[0]))
        unidades[u] = unidades.get(u, 0) + 1
        ok = (i >= 0) & (i < N)
        for k, col in zip(nombres[:5], range(5), strict=True):
            out[k][i[ok]] = d[ok, col]
        out[nombres[5]][i[ok]] = 2 * d[ok, 5] - d[ok, 4]  # compra agresiva menos venta agresiva, en monedas
    return out, unidades


def carga(s: str, hasta: int | None = None, series: list[str] | None = None) -> dict[str, np.ndarray]:
    """Las series de una moneda, opcionalmente CORTADAS en el minuto `hasta` (excluido): asi se prueba R1."""
    return {k: np.array(np.load(SALIDA / "base" / f"{s}_{k}.npy", mmap_mode="r")[:hasta]) for k in series or SERIES}


def main() -> None:
    (SALIDA / "base").mkdir(parents=True, exist_ok=True)
    resumen = {}
    for s in sys.argv[1:] or ACTIVOS:
        b, up = _pon(s, "perp")
        c, us = _pon(s, "spot")
        b.update(c)
        for k in ("oi", "fund"):
            x = np.load(TDIVC / f"{s}_{k}.npy")
            b[k] = np.full(N, np.nan)
            b[k][: len(x)] = x[:N]
        r = {"ficheros_perp": up, "ficheros_contado": us}
        for k in SERIES:
            np.save(SALIDA / "base" / f"{s}_{k}.npy", b[k])
            v = np.isfinite(b[k])
            a, z = int(np.argmax(v)), int(N - np.argmax(v[::-1]))
            r[k] = {"desde": str(ORIGEN + pd.Timedelta(minutes=a)), "hasta": str(ORIGEN + pd.Timedelta(minutes=z)), "huecos_dentro": int((~v[a:z]).sum())}
        resumen[s] = r
        print(s, json.dumps(r), flush=True)
    (SALIDA / "base" / "resumen.json").write_text(json.dumps(resumen, indent=1))


if __name__ == "__main__":
    main()
