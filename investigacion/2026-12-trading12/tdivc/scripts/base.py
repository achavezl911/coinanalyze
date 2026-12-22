"""Base de 1 minuto de TDIV: una matriz por serie y moneda, con el indice en minutos desde 2020-01-01T00:00Z.

Fuentes (solo lectura):
- Perpetuo de Binance: velas de 1 min publicas (precio, volumen y compra agresiva), 2020-01..2026-12-15.
- Contado de Binance y las otras bolsas: derivados v2 (hasta 2026-11-12).
- OI de Binance y Bybit en monedas: derivados v2; de Binance, ademas, los ficheros diarios de metricas hasta 12-15.
- Funding de Binance: derivados v2 y ficheros mensuales publicos.
Un dato ausente es NaN; nunca 0: la fuente publica OI = 0 cuando falla (481 lecturas en BTC, 215 en ETH, 201 en SOL) y aqui es un hueco. El valor de OI del minuto i es el que ya se conocia al CIERRE de ese minuto.
"""
from __future__ import annotations

import io
import json
import sys
import zipfile
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

VISION = Path("/datos/externo/binance-vision")
V2 = Path("/datos/derivados/v2")
SALIDA = Path("/datos/investigacion/trading12/tdivc")
ACTIVOS = ["BTC", "ETH", "SOL"]
ORIGEN = pd.Timestamp("2020-01-01", tz="UTC")
FIN = pd.Timestamp("2026-12-16", tz="UTC")
N = int((FIN - ORIGEN).total_seconds() // 60)
SERIES = ["o", "h", "l", "c", "v", "dperp", "vspot", "dspot", "oi", "oi_bybit", "fund", "dperp3", "vperp3", "dspot3", "vspot3"]


def minuto(ts) -> np.ndarray:
    """Marcas de tiempo -> minutos desde el origen (enteros)."""
    t = pd.DatetimeIndex(pd.to_datetime(ts, utc=True)).as_unit("ms").asi8
    return (t - ORIGEN.value // 1_000_000) // 60_000


def _csv(ruta: Path) -> pd.DataFrame:
    with zipfile.ZipFile(ruta) as z:
        crudo = z.read(z.namelist()[0])
    cabecera = 0 if crudo[:1].isalpha() else None
    return pd.read_csv(io.BytesIO(crudo), header=cabecera)


def _velas_perpetuo(s: str) -> dict[str, np.ndarray]:
    out = {k: np.full(N, np.nan) for k in ["o", "h", "l", "c", "v", "dperp"]}
    ficheros = sorted((VISION / "klines").glob(f"{s}USDT-1m-*.zip"))
    for f in ficheros:
        d = _csv(f).to_numpy(dtype=float)
        t = d[:, 0]
        t = np.where(t > 1e14, t / 1000, t)
        i = ((t - ORIGEN.value / 1e6) // 60_000).astype(int)
        ok = (i >= 0) & (i < N)
        i, d = i[ok], d[ok]
        for k, col in zip(["o", "h", "l", "c", "v"], [1, 2, 3, 4, 5], strict=True):
            out[k][i] = d[:, col]
        out["dperp"][i] = 2 * d[:, 9] - d[:, 5]
    return out


def _lee_v2(con, s: str, bolsa: str, mercado: str, cols: str) -> pd.DataFrame:
    ruta = V2 / "velas_1m" / f"bolsa={bolsa}" / f"mercado={mercado}" / f"simbolo={s}" / "*" / "*.parquet"
    return con.execute(
        f"select (epoch_ms(ts) - {ORIGEN.value // 1_000_000}) // 60000 as i, {cols} from read_parquet('{ruta}')"
        " where cobertura = 1"
    ).df()


def _pon(df: pd.DataFrame, col: str) -> np.ndarray:
    a = np.full(N, np.nan)
    a[df["i"].to_numpy(dtype=int)] = df[col].to_numpy(dtype=float)
    return a


def sin_ceros(x: np.ndarray) -> np.ndarray:
    """OI: un 0 publicado es una averia de la fuente, no que no haya posiciones."""
    return np.where(x > 0, x, np.nan)


def construye(s: str) -> dict:
    con = duckdb.connect()
    con.execute(f"SET memory_limit='5GB'; SET threads=6; SET temp_directory='{SALIDA}/tmp'; SET TimeZone='UTC'")
    b = _velas_perpetuo(s)
    delta = "compra_base - venta_base as d, volumen_base as v"
    spot = _lee_v2(con, s, "binance", "spot", delta)
    b["vspot"], b["dspot"] = _pon(spot, "v"), _pon(spot, "d")
    # suma de las tres bolsas: solo los minutos en que las tres tienen dato
    for mercado, nombre in [("perpetuo", "perp3"), ("spot", "spot3")]:
        partes = [_lee_v2(con, s, x, mercado, delta) for x in ["binance", "bybit", "okx"]]
        b["d" + nombre] = sum(_pon(p, "d") for p in partes)
        b["v" + nombre] = sum(_pon(p, "v") for p in partes)
    oi = _lee_v2(con, s, "binance", "perpetuo", "oi_base, funding_tasa, epoch_ms(funding_ts) as pago")
    b["oi"] = _pon(oi, "oi_base")
    fin_v2 = int(oi["i"].max()) + 1
    for f in sorted((VISION / "metrics").glob(f"{s}USDT-metrics-2026-1[12]-*.zip")):
        d = _csv(f)
        i = minuto(d["create_time"]) + 4  # inicio del cubo de 5 min: se conoce al cierre, como en v2
        ok = (i >= fin_v2) & (i < N)
        b["oi"][i[ok]] = d["sum_open_interest"].to_numpy(dtype=float)[ok]
    b["oi_bybit"] = _pon(_lee_v2(con, s, "bybit", "perpetuo", "oi_base"), "oi_base")
    b["oi"], b["oi_bybit"] = sin_ceros(b["oi"]), sin_ceros(b["oi_bybit"])
    # funding en el minuto del pago
    b["fund"] = np.zeros(N)
    pagos = {}
    p = oi.dropna(subset=["funding_tasa"])
    for t, r in zip(p["pago"].to_numpy(dtype=float), p["funding_tasa"].to_numpy(dtype=float), strict=True):
        pagos[int((t - ORIGEN.value / 1e6 + 30_000) // 60_000)] = r
    for f in sorted((VISION / "funding").glob(f"{s}USDT-fundingRate-2026-1[12].zip")):
        d = _csv(f).to_numpy()
        for fila in d:
            pagos.setdefault(int((float(fila[0]) - ORIGEN.value / 1e6 + 30_000) // 60_000), float(fila[-1]))
    for i, r in pagos.items():
        if 0 <= i < N:
            b["fund"][i] = r
    b["ultimo_pago"] = max(pagos)
    b["fund"][: max(min(pagos), 0)] = np.nan  # antes del primer pago conocido y 8 h despues del ultimo: no se sabe
    b["fund"][max(pagos) + 480:] = np.nan
    return b


def carga(s: str, hasta: int | None = None, series: list[str] | None = None) -> dict[str, np.ndarray]:
    """Las series de una moneda, opcionalmente CORTADAS en el minuto `hasta` (excluido): asi se prueba R1."""
    return {k: np.array(np.load(SALIDA / "base" / f"{s}_{k}.npy", mmap_mode="r")[:hasta]) for k in series or SERIES}


def main() -> None:
    (SALIDA / "base").mkdir(parents=True, exist_ok=True)
    (SALIDA / "tmp").mkdir(exist_ok=True)
    resumen = {}
    for s in sys.argv[1:] or ACTIVOS:
        b = construye(s)
        resumen[s] = {"ultimo_pago": str(ORIGEN + pd.Timedelta(minutes=b.pop("ultimo_pago")))}
        for k in SERIES:
            np.save(SALIDA / "base" / f"{s}_{k}.npy", b[k])
            v = np.isfinite(b[k])
            resumen[s][k] = [int(v.sum()), str(ORIGEN + pd.Timedelta(minutes=int(np.argmax(v)))),
                             str(ORIGEN + pd.Timedelta(minutes=int(N - np.argmax(v[::-1]))))]
        resumen[s]["pagos"] = int((np.nan_to_num(b["fund"]) != 0).sum())
        print(s, json.dumps(resumen[s], indent=1), flush=True)
    (SALIDA / "base" / "resumen.json").write_text(json.dumps(resumen, indent=1))


if __name__ == "__main__":
    main()
