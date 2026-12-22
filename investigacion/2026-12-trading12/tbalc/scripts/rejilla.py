"""Pasa las velas de 1 minuto de v2 a columnas .npy sobre la rejilla de minutos (una vez; ~1,3 GB).

Con cobertura 0 el volumen es NaN (hueco); con cobertura 1 y sin operaciones es 0 y el precio NaN.
Un OI <= 0 es un fallo de la fuente, no un dato: aqui, y solo aqui, se quita (NaN). No se rellena.
"""

from __future__ import annotations

import glob

import duckdb
import numpy as np
from lib import ACTIVOS, BOLSAS, DATOS, N_MIN, T0, V2, minuto

COLS = {("binance", "perpetuo"): ("apertura", "maximo", "minimo", "cierre", "compra_usd", "venta_usd", "oi_base",
                                  "funding_tasa"),
        ("binance", "spot"): ("maximo", "minimo", "cierre", "compra_usd", "venta_usd")}
RESTO = ("compra_usd", "venta_usd")
DOBLE = {"apertura", "maximo", "minimo", "cierre", "oi_base", "funding_tasa"}
# Lecturas a medias: tras diez ceros, la fuente volvio sumando poco a poco (de 2.772 a 25.848 BTC, con unos 28.000 antes y
# despues). Son el mismo fallo sin llegar a 0. Se quitan por su fecha y no con un umbral, que seria una definicion nueva.
OI_A_MEDIAS = {"BTC": ((minuto("2021-05-22T05:19"), minuto("2021-05-22T05:39")),)}  # los dos extremos incluidos


def oi_valido(activo: str, a: np.ndarray) -> np.ndarray:
    """El OI de la rejilla sin las lecturas que son un fallo de la fuente: <= 0 y las que llegaron a medias."""
    with np.errstate(invalid="ignore"):
        a = np.where(a > 0, a, np.nan)
    for i, f in OI_A_MEDIAS.get(activo, ()):
        a[i:f + 1] = np.nan
    return a


def main() -> None:
    (DATOS / "min").mkdir(parents=True, exist_ok=True)
    (DATOS / "tmp").mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.execute(f"SET memory_limit='5GB'; SET threads=4; SET temp_directory='{DATOS}/tmp'; SET TimeZone='UTC'")
    base = int(T0.timestamp())
    for activo in ACTIVOS:
        for bolsa in BOLSAS:
            for mercado in ("perpetuo", "spot"):
                fs = sorted(glob.glob(f"{V2}/velas_1m/bolsa={bolsa}/mercado={mercado}/simbolo={activo}/mes=*/datos.parquet"))
                cols = COLS.get((bolsa, mercado), RESTO)
                r = con.execute(f"SELECT (epoch(ts)::BIGINT - {base}) // 60 AS i, {', '.join(cols)} "
                                f"FROM read_parquet({fs!r}, hive_partitioning=0)").fetchnumpy()
                i = np.asarray(r["i"], np.int64)
                assert len(np.unique(i)) == len(i)
                ok = (i >= 0) & (i < N_MIN)
                for c in cols:
                    v = np.ma.filled(np.ma.asarray(r[c], float), np.nan)
                    a = np.full(N_MIN, np.nan, np.float64 if c in DOBLE else np.float32)
                    a[i[ok]] = v[ok]
                    if c == "oi_base":
                        n = int(np.isfinite(a).sum())
                        a = oi_valido(activo, a)
                        print(activo, "OI quitado por fallo de la fuente:", n - int(np.isfinite(a).sum()), "de", n, flush=True)
                    np.save(DATOS / "min" / f"{activo}_{bolsa}_{mercado}_{c}.npy", a)
                print(activo, bolsa, mercado, len(i), int(np.isfinite(a).sum()), flush=True)


if __name__ == "__main__":
    main()
