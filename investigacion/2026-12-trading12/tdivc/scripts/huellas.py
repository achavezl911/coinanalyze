"""HASHES.tsv: sha256 de cada fichero de la entrega, de cada matriz de la base y de cada grupo de ficheros crudos que se leyo.

Un grupo se resume en una linea: sha256 de sus lineas «ruta tamano sha256» ordenadas, con cuantos ficheros y bytes son.
"""
from __future__ import annotations

import hashlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import base as B
import lib as L
import pandas as pd
from mide import AQUI

LIQ = Path("/datos/externo/libro-produccion/liq-evento")


def sha(p: Path) -> str:
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def crudos() -> dict[str, list[Path]]:
    """Lo mismo que abren base.py y mide_banco.py, por grupos."""
    g = {}
    for s in L.ACTIVOS:
        g[f"binance-vision/klines {s}"] = list((B.VISION / "klines").glob(f"{s}USDT-1m-*.zip"))
        g[f"binance-vision/metrics {s} 2026-11..12"] = list((B.VISION / "metrics").glob(f"{s}USDT-metrics-2026-1[12]-*.zip"))
        g[f"binance-vision/funding {s} 2026-11..12"] = list((B.VISION / "funding").glob(f"{s}USDT-fundingRate-2026-1[12].zip"))
        g[f"derivados/v2/velas_1m {s}"] = list((B.V2 / "velas_1m").glob(f"bolsa=*/mercado=*/simbolo={s}/*/*.parquet"))
    g["libro-produccion/liq-evento"] = list(LIQ.glob("liq-evento-2026-*.psv.gz"))
    return g


def main() -> None:
    filas = []
    with ThreadPoolExecutor(4) as ex:
        for nom, fs in crudos().items():
            fs = sorted(fs)
            lineas = [f"{p} {p.stat().st_size} {h}" for p, h in zip(fs, ex.map(sha, fs), strict=True)]
            filas.append({"clase": "crudo", "que": nom, "ficheros": len(fs), "bytes": sum(p.stat().st_size for p in fs),
                          "sha256": hashlib.sha256("\n".join(lineas).encode()).hexdigest()})
        for clase, raiz in (("base", L.SALIDA / "base"), ("tendencia", L.SALIDA / "tendencia"), ("entrega", AQUI)):
            fs = sorted(p for p in raiz.rglob("*") if p.is_file() and "__pycache__" not in p.parts and p.name not in ("HASHES.tsv", ".gitignore"))
            filas += [{"clase": clase, "que": str(p.relative_to(raiz)), "ficheros": 1, "bytes": p.stat().st_size, "sha256": h}
                      for p, h in zip(fs, ex.map(sha, fs), strict=True)]
    pd.DataFrame(filas).to_csv(AQUI / "HASHES.tsv", sep="\t", index=False)
    print(len(filas), "lineas en HASHES.tsv")


if __name__ == "__main__":
    main()
