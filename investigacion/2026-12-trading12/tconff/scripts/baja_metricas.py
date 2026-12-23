"""Baja otra vez las metricas publicas (OI) de los dias que la bolsa volvio a publicar con la etiqueta buena. A una carpeta propia: la compartida no se toca.

  baja_metricas.py DESTINO [DESDE HASTA]    por omision 2026-07-20..2026-11-15, los ultimos dias primero

Un fichero cada 6,5 s y de uno en uno: esta maquina y la de captura salen a internet por la misma direccion. Con un 403, 418 o 429 se para y no reintenta.
"""
from __future__ import annotations

import sys
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

import pandas as pd

URL = "https://data.binance.vision/data/futures/um/daily/metrics/{s}USDT/{f}"
PAUSA = 6.5


def main() -> None:
    d = Path(sys.argv[1])
    d.mkdir(parents=True, exist_ok=True)
    desde, hasta = sys.argv[2:4] if len(sys.argv) > 3 else ("2026-07-20", "2026-11-15")
    for dia in pd.date_range(desde, hasta)[::-1]:
        for s in ("BTC", "ETH", "SOL"):
            f = d / f"{s}USDT-metrics-{dia:%Y-%m-%d}.zip"
            if f.exists():
                continue
            t0 = time.monotonic()
            try:
                with urllib.request.urlopen(urllib.request.Request(URL.format(s=s, f=f.name), headers={"User-Agent": "Mozilla/5.0"}), timeout=60) as r:
                    dato = r.read()
            except urllib.error.HTTPError as x:
                if x.code in (403, 418, 429):
                    raise SystemExit(f"la bolsa ha dicho {x.code} con {f.name}: se para aqui") from x
                print(f.name, x.code, flush=True)
                time.sleep(PAUSA)
                continue
            f.with_suffix(".parte").write_bytes(dato)
            with zipfile.ZipFile(f.with_suffix(".parte")) as z:
                assert z.testzip() is None, f.name
            f.with_suffix(".parte").rename(f)
            print(f.name, len(dato), flush=True)
            time.sleep(max(0.0, PAUSA - (time.monotonic() - t0)))
    print("bajada terminada", flush=True)


if __name__ == "__main__":
    main()
