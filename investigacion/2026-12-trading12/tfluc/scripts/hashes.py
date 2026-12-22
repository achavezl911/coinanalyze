"""HASHES.tsv: sha256 de cada fichero publicado y, por grupo de insumos, el sha256 de la lista «nombre sha256» de sus ficheros."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path

from comun import ACTIVOS, AQUI, OFICIAL, PROPIO, V2, VISION
from e2 import MESES, REJILLAS


def sha(f: Path) -> str:
    h = hashlib.sha256()
    with f.open("rb") as g:
        while x := g.read(1 << 22):
            h.update(x)
    return h.hexdigest()


def main() -> None:
    liq = os.environ.get("LIQ")
    grupos = {
        "velas publicas de 1 min": [f for s in ACTIVOS for f in (VISION / "klines").glob(f"{s}USDT-1m-*.zip")],
        "metricas publicas (OI y cuentas)": [f for s in ACTIVOS for f in (VISION / "metrics").glob(f"{s}USDT-metrics-*.zip")],
        "funding publico 2026-11 y 12": [f for s in ACTIVOS for f in (VISION / "funding").glob(f"{s}USDT-fundingRate-2026-1[12].zip")],
        "profundidad publica BTC": list((VISION / "bookdepth").glob("BTCUSDT-bookDepth-*.zip")),
        "ratio de cuentas de Bybit": [OFICIAL / f"bybit_ratio_cuentas_1h_{s}USDT.csv" for s in ACTIVOS],
        "velas derivadas v2 (seis mercados)": [f for s in ACTIVOS for f in (V2 / "velas_1m").glob(f"bolsa=*/mercado=*/simbolo={s}/*/*.parquet")],
        "captura propia: flujo por minuto": list((PROPIO / "copia-dato/flujo-minuto").glob("flujo-minuto-*.psv.gz")),
        "captura propia: libro por minuto": list((PROPIO / "copia-dato/libro-minuto").glob("libro-minuto-*.psv.gz")),
        "captura propia: liquidaciones": list((PROPIO / "liq-evento").glob("liq-evento-*.psv.gz")),
        "liquidaciones publicas (dia 1 de cada mes)": [f for s in ACTIVOS for f in Path(liq).glob(f"*_liquidations_*{s}USDT.csv.gz")] if liq else [],
        "rejillas de 1 s de BTC (estudio de contexto)": [Path(REJILLAS) / f"s1_{k}_BTC_{m}.npz" for t in ("ajuste", "seleccion", "usado") for m in MESES[t] for k in ("futuros", "spot")],
    }
    with (AQUI / "HASHES.tsv").open("w") as g:
        g.write("clase\tque\tficheros\tbytes\tsha256\n")
        for nom, fs in grupos.items():
            fs = sorted(fs)
            lista = "".join(f"{f.name} {sha(f)}\n" for f in fs)
            g.write(f"insumo\t{nom}\t{len(fs)}\t{sum(f.stat().st_size for f in fs)}\t{hashlib.sha256(lista.encode()).hexdigest()}\n")
            print(nom, len(fs), flush=True)
        for f in sorted(AQUI.rglob("*")):
            if f.is_file() and f.name != "HASHES.tsv" and "__pycache__" not in f.parts:
                g.write(f"publicado\t{f.relative_to(AQUI)}\t1\t{f.stat().st_size}\t{sha(f)}\n")


if __name__ == "__main__":
    main()
